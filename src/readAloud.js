// Read an answer with the speech service, one part at a time, and hand over to the
// device's voice if anything goes wrong.
export const FIRST_PART_MS = 12000;

function within(milliseconds, promise) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error('The speech service took too long.')), milliseconds);
  });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
}

/**
 * fetchPart(index) resolves to {parts, audio}; play(audio) resolves when it has been heard.
 * isCurrent() turns false once the person stops or moves on.
 * fallback(rest) speaks the unheard text on the device; rest is undefined for all of it.
 */
export async function readAloud({fetchPart, play, isCurrent, started, fallback, done, firstPartMs = FIRST_PART_MS}) {
  let parts, next = within(firstPartMs, fetchPart(0));
  for (let index = 0; !parts || index < parts.length; index++) {
    try {
      const reply = await next;
      if (!isCurrent()) return;
      parts = reply.parts;
      if (index + 1 < parts.length) {
        next = fetchPart(index + 1);
        next.catch(() => {}); // reported when its turn comes
      }
      if (index === 0) started();
      await play(reply.audio);
      if (!isCurrent()) return;
    } catch {
      if (isCurrent()) await fallback(parts?.slice(index).join(' '));
      return;
    }
  }
  done();
}
