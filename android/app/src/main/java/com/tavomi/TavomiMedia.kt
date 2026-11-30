package com.tavomi

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import com.facebook.react.modules.core.DeviceEventManagerModule
import com.facebook.react.ReactPackage
import com.facebook.react.bridge.*
import com.facebook.react.uimanager.ViewManager
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import kotlin.math.min
import kotlin.math.sqrt

private fun writePcmAndMeasure(samples: ShortArray, count: Int, pcm: ByteBuffer): Double {
  pcm.clear()
  var energy = 0.0
  for (i in 0 until count) {
    val amplitude = samples[i] / 32768.0
    energy += amplitude * amplitude
    pcm.putShort(samples[i])
  }
  return min(1.0, 4.0 * sqrt(energy / count))
}

class TavomiMediaPackage : ReactPackage {
  override fun createNativeModules(context: ReactApplicationContext): List<NativeModule> = listOf(TavomiMedia(context))
  override fun createViewManagers(context: ReactApplicationContext): List<ViewManager<*, *>> = emptyList()
}

class TavomiMedia(private val context: ReactApplicationContext) : ReactContextBaseJavaModule(context) {
  override fun getName() = "TavomiMedia"
  override fun getConstants(): MutableMap<String, Any> = mutableMapOf("apiOrigin" to BuildConfig.TAVOMI_API_URL)
  private fun emit(kind: String, message: String = "", level: Double = 0.0) {
    if (!context.hasActiveReactInstance()) return
    val event = Arguments.createMap().apply { putString("kind", kind); putString("message", message); putDouble("level", level) }
    context.getJSModule(DeviceEventManagerModule.RCTDeviceEventEmitter::class.java).emit("tavomiMedia", event)
  }
  @ReactMethod fun addListener(eventName: String) {}
  @ReactMethod fun removeListeners(count: Int) {}
  private var recorder: AudioRecord? = null
  private var writer: Thread? = null
  private var file: File? = null
  @Volatile private var running = false
  @Volatile private var measuredLevel = 0.0
  @Volatile private var captureError: Exception? = null
  private var tts: TextToSpeech? = null
  private var ttsReady = false
  private var player: MediaPlayer? = null

  private fun header(bytes: Int): ByteArray = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN).apply {
    put("RIFF".toByteArray()).putInt(36 + bytes).put("WAVEfmt ".toByteArray())
    putInt(16).putShort(1).putShort(1).putInt(16000).putInt(32000).putShort(2).putShort(16)
    put("data".toByteArray()).putInt(bytes)
  }.array()

  @SuppressLint("MissingPermission")
  @ReactMethod fun startCapture(promise: Promise) {
    if (running) { promise.reject("recording", "A recording is already in progress."); return }
    try {
      val size = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
      require(size > 0) { "The device could not open a 16 kHz microphone." }
      val audio = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, size * 2)
      recorder = audio
      require(audio.state == AudioRecord.STATE_INITIALIZED) { "Microphone is unavailable." }
      val output = File.createTempFile("tavomi-voice-", ".wav", context.cacheDir)
      file = output
      audio.startRecording()
      require(audio.recordingState == AudioRecord.RECORDSTATE_RECORDING) { "Recording did not start." }
      running = true; measuredLevel = 0.0; captureError = null
      writer = Thread {
        try {
          RandomAccessFile(output, "rw").use { out ->
            out.write(header(0))
            // Keep the device's required internal buffer, but measure at most 50 ms per read.
            val buffer = ShortArray(min(size, 800))
            val pcm = ByteBuffer.allocate(buffer.size * 2).order(ByteOrder.LITTLE_ENDIAN)
            while (running) {
              val count = audio.read(buffer, 0, buffer.size)
              if (count < 0 && running) throw IllegalStateException("Microphone stopped unexpectedly.")
              if (count <= 0) { measuredLevel = 0.0; continue }
              measuredLevel = writePcmAndMeasure(buffer, count, pcm)
              out.write(pcm.array(), 0, count * 2)
            }
            val bytes = (out.length() - 44).toInt()
            out.seek(0); out.write(header(bytes))
          }
        } catch (e: Exception) { captureError = e; measuredLevel = 0.0 }
      }.also { it.start() }
      promise.resolve(true)
    } catch (e: Exception) {
      running = false; recorder?.release(); recorder = null; file?.delete(); file = null
      promise.reject("microphone", e)
    }
  }

  @ReactMethod fun level(promise: Promise) { promise.resolve(measuredLevel) }
  @ReactMethod fun stopCapture(promise: Promise) {
    val path = file
    try {
      running = false
      recorder?.stop(); writer?.join(2500)
      if (writer?.isAlive == true) throw IllegalStateException("Recording did not finish.")
      captureError?.let { throw it }
      promise.resolve(path?.absolutePath)
    } catch (e: Exception) { path?.delete(); promise.reject("microphone", e) }
    finally { recorder?.release(); recorder = null; file = null; writer = null; measuredLevel = 0.0 }
  }

  @ReactMethod fun speak(text: String, language: String, requestId: String, rate: Double, promise: Promise) {
    UiThreadUtil.runOnUiThread {
      fun say() {
        val engine = tts
        if (engine == null || engine.setLanguage(Locale.forLanguageTag(language)) < TextToSpeech.LANG_AVAILABLE) {
          promise.reject("voice", "Install a speech voice for this language in device settings."); return
        }
        engine.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
          override fun onStart(utteranceId: String?) {}
          override fun onDone(utteranceId: String?) { emit("speechEnd", utteranceId.orEmpty()) }
          @Deprecated("Deprecated in Java")
          override fun onError(utteranceId: String?) { emit("speechError", utteranceId.orEmpty()) }
        })
        engine.setSpeechRate(rate.coerceIn(0.5, 1.5).toFloat())
        val result = engine.speak(text, TextToSpeech.QUEUE_FLUSH, null, requestId)
        if (result == TextToSpeech.ERROR) promise.reject("voice", "The device could not speak this answer.") else promise.resolve(true)
      }
      if (ttsReady) say()
      else {
        tts?.shutdown()
        tts = TextToSpeech(context) { status ->
          ttsReady = status == TextToSpeech.SUCCESS
          if (ttsReady) say() else promise.reject("voice", "Device speech is unavailable.")
        }
      }
    }
  }
  @ReactMethod fun stopSpeech() { tts?.stop() }
  @ReactMethod fun playRecording(url: String, requestId: String, promise: Promise) {
    stopRecordingPlayback()
    val audio = MediaPlayer()
    player = audio
    try {
      audio.setDataSource(url)
      audio.setOnPreparedListener { if (player === it) { it.start(); promise.resolve(true) } }
      audio.setOnErrorListener { _, _, _ -> if (player === audio) { stopRecordingPlayback(); emit("playbackError", requestId) }; promise.reject("playback", "The audio could not be played."); true }
      audio.setOnCompletionListener { if (player === it) { stopRecordingPlayback(); emit("playbackEnd", requestId) } }
      audio.prepareAsync()
    } catch (e: Exception) { stopRecordingPlayback(); promise.reject("playback", e) }
  }
  @ReactMethod fun stopRecordingPlayback() { player?.release(); player = null }
  override fun invalidate() {
    running = false; runCatching { recorder?.stop() }; writer?.join(2500)
    recorder?.release(); file?.delete(); tts?.shutdown(); stopRecordingPlayback()
    super.invalidate()
  }
}
