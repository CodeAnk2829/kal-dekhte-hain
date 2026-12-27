// Records a spoken question and plays Kal's answers. Nothing is recorded until `record` is called.

const RATE = 16_000; // what Sarvam works best with
const LONGEST = 28_000; // ms. Sarvam takes at most 30 seconds.
const PAUSE = 1_600; // ms of quiet after some speech means the question is finished
const NO_SPEECH = 8_000; // ms to wait for the first word
const LOUD = 0.012; // quieter than this is never speech
const NO_SOUND = 0.00001; // a real room is never this quiet
const CHECK = 100; // ms

let sound: AudioContext | undefined;

/** Browsers allow sound only after a click, so call this from one. */
export function wake(): AudioContext {
  sound ??= new AudioContext();
  void sound.resume();
  return sound;
}

export interface Recording {
  /** Stops listening and hands over what was said */
  finish: () => void;
  /** Stops listening and throws it away */
  cancel: () => void;
}

interface Handlers {
  onStart: () => void;
  /** How loud it is now, from 0 to 1 */
  onLevel: (level: number) => void;
  onDone: (wav: ArrayBuffer) => void;
  onProblem: (reason: string) => void;
}

export function record({ onStart, onLevel, onDone, onProblem }: Handlers): Recording {
  let over = false;
  let stop: ((keep: boolean) => void) | undefined;
  const end = (keep: boolean) => {
    if (over) return;
    over = true;
    stop?.(keep);
  };
  const fail = (reason: string) => {
    end(false);
    onProblem(reason);
  };

  const start = async () => {
    const context = wake();
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const release = () => stream.getTracks().forEach((track) => track.stop());
    if (over) return release(); // cancelled while the browser was asking

    const ear = context.createAnalyser();
    const source = context.createMediaStreamSource(stream);
    source.connect(ear);
    const samples = new Float32Array(ear.fftSize);
    const recorder = new MediaRecorder(stream);
    const parts: Blob[] = [];
    recorder.ondataavailable = ({ data }) => parts.push(data);

    const began = Date.now();
    const hears = speechDetector();
    let works = false;
    const timer = setInterval(() => {
      ear.getFloatTimeDomainData(samples);
      const loudness = Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length);
      works ||= loudness > NO_SOUND;
      onLevel(Math.min(1, loudness * 8));
      const passed = Date.now() - began;
      const heard = hears(loudness, passed);
      if (heard === "finished" || passed > LONGEST) end(true);
      else if (heard === "nothing" && passed > NO_SPEECH) {
        fail(works ? "I didn't hear anything. Try again, a little closer to the microphone."
          : "The microphone sent no sound. Check that your browser may use it in System Settings > Privacy & Security > Microphone.");
      }
    }, CHECK);

    stop = (keep) => {
      clearInterval(timer);
      recorder.onstop = () => {
        release();
        source.disconnect();
        if (!keep) return;
        new Blob(parts).arrayBuffer().then(toWav).then(onDone, () => onProblem("That recording can't be read. Try again, or type your question."));
      };
      recorder.stop();
    };
    recorder.start();
    onStart();
  };
  start().catch((error: unknown) => {
    if (!over) fail(reasonFor(error));
  });
  return { finish: () => end(true), cancel: () => end(false) };
}

/** Tells speech from the room's own noise, which it learns from the quietest moments. */
export function speechDetector() {
  let quietest = Infinity;
  let last = 0; // when speech was last heard
  return (loudness: number, time: number): "nothing" | "speaking" | "finished" => {
    if (loudness > NO_SOUND) quietest = Math.min(quietest, loudness); // a microphone often starts with no sound at all
    if (loudness > Math.max(LOUD, quietest * 3)) last = time;
    if (!last) return "nothing";
    return time - last > PAUSE ? "finished" : "speaking";
  };
}

function reasonFor(error: unknown): string {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError") return "This page may not use the microphone. Allow it in your browser, next to the address, then try again.";
  if (name === "NotFoundError") return "No microphone was found. Connect one, or type your question.";
  return "The microphone can't be used here. Type your question instead.";
}

/** The browser reads its own recording and changes it to the right rate. */
async function toWav(recorded: ArrayBuffer): Promise<ArrayBuffer> {
  const audio = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(recorded);
  const samples = new Float32Array(audio.length);
  for (let n = 0; n < audio.numberOfChannels; n++) {
    audio.getChannelData(n).forEach((x, i) => { samples[i]! += x / audio.numberOfChannels; });
  }
  return wavOf(samples);
}

/** A WAV file: 16 bits, one channel. */
export function wavOf(samples: Float32Array): ArrayBuffer {
  const size = samples.length * 2;
  const file = new DataView(new ArrayBuffer(44 + size));
  const write = (at: number, text: string) => [...text].forEach((c, i) => file.setUint8(at + i, c.charCodeAt(0)));
  write(0, "RIFF");
  file.setUint32(4, 36 + size, true);
  write(8, "WAVEfmt ");
  file.setUint32(16, 16, true);
  file.setUint16(20, 1, true); // plain samples
  file.setUint16(22, 1, true); // one channel
  file.setUint32(24, RATE, true);
  file.setUint32(28, RATE * 2, true);
  file.setUint16(32, 2, true);
  file.setUint16(34, 16, true);
  write(36, "data");
  file.setUint32(40, size, true);
  samples.forEach((x, i) => file.setInt16(44 + i * 2, Math.max(-1, Math.min(1, x)) * 0x7fff, true));
  return file.buffer;
}

/** Plays a sound file, and returns a way to stop it. `onEnd` is called when it is over, not when it was stopped. */
export async function play(file: ArrayBuffer, onEnd: () => void): Promise<() => void> {
  const context = wake();
  const source = context.createBufferSource();
  source.buffer = await context.decodeAudioData(file);
  source.connect(context.destination);
  source.onended = onEnd;
  source.start();
  return () => {
    source.onended = null;
    source.stop();
  };
}
