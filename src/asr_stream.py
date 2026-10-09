import os
import subprocess
import tempfile
import time

from faster_whisper import WhisperModel


class StreamingASR:
    """Chunked Whisper transcription that simulates a real-time stream and records latency."""

    def __init__(self, asr_cfg):
        self.cfg = asr_cfg
        self.model = None
        self.device_used = None
        self._load()

    def _load(self):
        tried = [(self.cfg["device"], self.cfg["compute_type"])]
        if self.cfg["device"] != "cpu":
            tried.append(("cpu", self.cfg["cpu_fallback_compute_type"]))
        last_err = None
        for device, compute_type in tried:
            try:
                t0 = time.time()
                self.model = WhisperModel(
                    self.cfg["model"], device=device, compute_type=compute_type,
                    local_files_only=True,
                )
                self.device_used = f"{device}/{compute_type}"
                self.load_seconds = time.time() - t0
                return
            except Exception as e:  # noqa: BLE001 - fall through to next backend
                last_err = e
        raise RuntimeError(f"no usable ASR backend: {last_err}")

    def _chunk_wav(self, wav_path, start_s, dur_s):
        fd, path = tempfile.mkstemp(suffix=".wav", dir=os.path.dirname(wav_path))
        os.close(fd)
        cmd = [
            "ffmpeg", "-y", "-v", "error", "-ss", str(start_s), "-t", str(dur_s),
            "-i", wav_path, "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", path,
        ]
        subprocess.run(cmd, check=True)
        return path

    def transcribe_chunk(self, wav_path, initial_prompt=None):
        segments, info = self.model.transcribe(
            wav_path,
            language=self.cfg["language"],
            beam_size=self.cfg["beam_size"],
            vad_filter=self.cfg["vad_filter"],
            condition_on_previous_text=self.cfg["condition_on_previous_text"],
            initial_prompt=initial_prompt,
        )
        parts = [seg.text.strip() for seg in segments]
        return " ".join(p for p in parts if p)

    def stream_file(self, wav_path, chunk_s=15.0, overlap_s=1.5, initial_prompt=None):
        """Yield dicts: {start, end, text, asr_seconds} per chunk, with overlap deduped."""
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", wav_path],
            capture_output=True, text=True, check=True,
        )
        total = float(probe.stdout.strip())
        prev_tail = []
        t = 0.0
        while t < total - 0.01:
            dur = min(chunk_s + overlap_s, total - t)
            tmp = self._chunk_wav(wav_path, t, dur)
            try:
                t0 = time.time()
                text = self.transcribe_chunk(tmp, initial_prompt=initial_prompt)
                asr_seconds = time.time() - t0
            finally:
                os.unlink(tmp)
            words = text.split()
            cut = 0
            for n in range(min(5, len(prev_tail), len(words)), 0, -1):
                if [w.lower().strip(".,!?") for w in words[:n]] == [w.lower().strip(".,!?") for w in prev_tail[-n:]]:
                    cut = n
                    break
            text = " ".join(words[cut:])
            prev_tail = words
            yield {
                "start": round(t, 2),
                "end": round(t + dur - overlap_s, 2) if t + dur < total else round(total, 2),
                "text": text,
                "asr_seconds": round(asr_seconds, 2),
            }
            t += chunk_s
