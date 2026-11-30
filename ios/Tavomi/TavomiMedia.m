#import <AVFoundation/AVFoundation.h>
#import <React/RCTEventEmitter.h>

#if __IPHONE_OS_VERSION_MAX_ALLOWED >= 260000
static const AVAudioSessionCategoryOptions bluetoothInput = AVAudioSessionCategoryOptionAllowBluetoothHFP;
#else
static const AVAudioSessionCategoryOptions bluetoothInput = AVAudioSessionCategoryOptionAllowBluetooth;
#endif

@interface TavomiMedia : RCTEventEmitter <RCTBridgeModule, AVAudioPlayerDelegate, AVSpeechSynthesizerDelegate>
@property(nonatomic, strong) AVAudioRecorder *recorder;
@property(nonatomic, strong) AVSpeechSynthesizer *synthesizer;
@property(nonatomic, strong) AVAudioPlayer *player;
@property(nonatomic, strong) NSURLSessionDataTask *audioDownload;
@property(nonatomic, copy) NSString *playId;
@property(nonatomic, copy) NSString *speechId;
@property(nonatomic, strong) AVSpeechUtterance *spoken;
@property(nonatomic) BOOL hasListeners;
@end

@implementation TavomiMedia
RCT_EXPORT_MODULE();
+ (BOOL)requiresMainQueueSetup { return YES; }
- (dispatch_queue_t)methodQueue { return dispatch_get_main_queue(); }

- (NSArray<NSString *> *)supportedEvents { return @[@"tavomiMedia"]; }
- (void)startObserving { self.hasListeners = YES; }
- (void)stopObserving { self.hasListeners = NO; }
- (void)event:(NSString *)kind message:(NSString *)message level:(double)level {
  if (self.hasListeners) [self sendEventWithName:@"tavomiMedia" body:@{@"kind":kind,@"message":message ?: @"",@"level":@(level)}];
}

- (NSDictionary *)constantsToExport {
  NSString *clientId = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"TavomiGoogleIosClientId"];
  NSString *origin = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"TavomiAPIOrigin"];
  return @{@"googleIosClientId": clientId ?: @"", @"apiOrigin": origin ?: @""};
}

RCT_EXPORT_METHOD(startCapture:(RCTPromiseResolveBlock)resolve rejecter:(RCTPromiseRejectBlock)reject) {
  AVAudioSession *session = AVAudioSession.sharedInstance;
  [session requestRecordPermission:^(BOOL allowed) {
    dispatch_async(dispatch_get_main_queue(), ^{
      if (!allowed) { reject(@"permission", @"Microphone access was denied. Allow it in Settings or type your question.", nil); return; }
      NSError *err = nil;
      if (![session setCategory:AVAudioSessionCategoryPlayAndRecord mode:AVAudioSessionModeDefault options:(AVAudioSessionCategoryOptionDefaultToSpeaker | bluetoothInput) error:&err] ||
          ![session setActive:YES error:&err]) { reject(@"microphone", @"The microphone is unavailable.", err); return; }
      NSString *name = [NSUUID.UUID.UUIDString stringByAppendingPathExtension:@"wav"];
      NSURL *url = [NSURL fileURLWithPath:[NSTemporaryDirectory() stringByAppendingPathComponent:name]];
      NSDictionary *settings = @{ AVFormatIDKey: @(kAudioFormatLinearPCM), AVSampleRateKey: @16000, AVNumberOfChannelsKey: @1,
        AVLinearPCMBitDepthKey: @16, AVLinearPCMIsFloatKey: @NO, AVLinearPCMIsBigEndianKey: @NO };
      self.recorder = [[AVAudioRecorder alloc] initWithURL:url settings:settings error:&err];
      self.recorder.meteringEnabled = YES;
      if (![self.recorder record]) {
        self.recorder = nil; [NSFileManager.defaultManager removeItemAtURL:url error:nil];
        [session setActive:NO error:nil];
        reject(@"microphone", @"Recording could not start.", err); return;
      }
      resolve(@YES);
    });
  }];
}

RCT_EXPORT_METHOD(level:(RCTPromiseResolveBlock)resolve rejecter:(RCTPromiseRejectBlock)reject) {
  if (!self.recorder.recording) { resolve(@0); return; }
  [self.recorder updateMeters];
  resolve(@(MIN(1.0, 4.0 * pow(10.0, [self.recorder averagePowerForChannel:0] / 20.0))));
}
RCT_EXPORT_METHOD(stopCapture:(RCTPromiseResolveBlock)resolve rejecter:(RCTPromiseRejectBlock)reject) {
  NSString *path = self.recorder.url.path;
  [self.recorder stop]; self.recorder = nil;
  [AVAudioSession.sharedInstance setActive:NO withOptions:AVAudioSessionSetActiveOptionNotifyOthersOnDeactivation error:nil];
  resolve(path);
}

RCT_EXPORT_METHOD(speak:(NSString *)text language:(NSString *)language requestId:(NSString *)requestId rate:(double)rate resolver:(RCTPromiseResolveBlock)resolve rejecter:(RCTPromiseRejectBlock)reject) {
  AVSpeechSynthesisVoice *voice = [AVSpeechSynthesisVoice voiceWithLanguage:language];
  if (!voice || ![voice.language.lowercaseString hasPrefix:[[language componentsSeparatedByString:@"-"].firstObject lowercaseString]]) {
    reject(@"voice", @"Install a speech voice for this language in device settings.", nil); return;
  }
  if (!self.synthesizer) self.synthesizer = [[AVSpeechSynthesizer alloc] init];
  [self.synthesizer stopSpeakingAtBoundary:AVSpeechBoundaryImmediate];
  [AVAudioSession.sharedInstance setCategory:AVAudioSessionCategoryPlayback error:nil];
  AVSpeechUtterance *utterance = [AVSpeechUtterance speechUtteranceWithString:text];
  utterance.rate = AVSpeechUtteranceDefaultSpeechRate * fmax(0.5, fmin(rate, 1.5));
  self.synthesizer.delegate = self; self.spoken = utterance; self.speechId = requestId;
  utterance.voice = voice;
  [self.synthesizer speakUtterance:utterance]; resolve(@YES);
}
RCT_EXPORT_METHOD(stopSpeech) { [self.synthesizer stopSpeakingAtBoundary:AVSpeechBoundaryImmediate]; }
- (void)speechSynthesizer:(AVSpeechSynthesizer *)synthesizer didFinishSpeechUtterance:(AVSpeechUtterance *)utterance {
  if (utterance == self.spoken) [self event:@"speechEnd" message:self.speechId level:0];
}
RCT_EXPORT_METHOD(playRecording:(NSString *)url requestId:(NSString *)requestId resolver:(RCTPromiseResolveBlock)resolve rejecter:(RCTPromiseRejectBlock)reject) {
  NSURL *source = [NSURL URLWithString:url];
  if (!source) { reject(@"audio", @"This recording could not be opened.", nil); return; }
  [self stopRecordingPlayback]; self.playId = requestId;
  self.audioDownload = [NSURLSession.sharedSession dataTaskWithURL:source completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
    dispatch_async(dispatch_get_main_queue(), ^{
      if (![self.playId isEqual:requestId]) { reject(@"cancelled", @"Playback stopped.", nil); return; }
      if (error || !data.length || ([response isKindOfClass:NSHTTPURLResponse.class] && ((NSHTTPURLResponse *)response).statusCode >= 400)) {
        reject(@"audio", @"This recording could not be downloaded.", error); return;
      }
      NSError *decodeError = nil;
      self.player = [[AVAudioPlayer alloc] initWithData:data error:&decodeError]; self.player.delegate = self;
      [AVAudioSession.sharedInstance setCategory:AVAudioSessionCategoryPlayback error:nil];
      if (![self.player play]) { reject(@"audio", @"This recording could not be played.", decodeError); return; }
      resolve(@YES);
    });
  }];
  [self.audioDownload resume];
}
- (void)audioPlayerDidFinishPlaying:(AVAudioPlayer *)player successfully:(BOOL)flag {
  if (player == self.player) [self event:flag ? @"playbackEnd" : @"playbackError" message:self.playId level:0];
}
- (void)audioPlayerDecodeErrorDidOccur:(AVAudioPlayer *)player error:(NSError *)error {
  if (player == self.player) [self event:@"playbackError" message:self.playId level:0];
}
RCT_EXPORT_METHOD(stopRecordingPlayback) {
  self.playId = nil; [self.audioDownload cancel]; self.audioDownload = nil; [self.player stop]; self.player = nil;
}
@end
