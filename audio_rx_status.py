"""Fresh, JSON-safe per-channel telemetry from *received* AES67 PCM only.

No frame state, offline simulations, or replayed capture data belong here.
Status distinguishes valid zero samples from absence of samples. Clip is latched
briefly so a one-second feedback poll can observe transient clipping.
"""
import hashlib
import json
import math
import time

FRESH_FOR = .75
CLIP_HOLD = 2.5
LOW_DBFS = -60.
LEVEL_STATES = ('SIGNAL','LOW','SILENT','CLIP','WAITING','NO_PACKETS','ERROR','STALE')

def channel_id(stream, index):
    # Names can change. Include the actual stream selection and channel.
    identity = [stream.source, stream.group, stream.port, stream.pt,
                stream.bits, stream.channels, stream.rate, index]
    return 'rx-' + hashlib.sha256(json.dumps(identity,separators=(',',':')).encode()).hexdigest()[:24]

def dbfs(value):
    return round(value, 2) if math.isfinite(value) else None

class RxStatus:
    def __init__(self, stream):
        self.stream = stream
        self.last_update = None
        self.last_sample = None
        self.clip_until = [0.] * stream.channels
        self.values = []
        self.status = 'WAITING'
        self.packets = self.gaps = self.rejected = 0

    def update(self, block, error=None, now=None):
        now = time.monotonic() if now is None else now
        self.last_update = now
        self.packets = block['packets']; self.gaps = block['gaps']; self.rejected = block['rejected']
        if error or not block['live']:
            self.values = []
            self.last_sample = None
            self.clip_until = [0.] * self.stream.channels
            self.status = 'ERROR' if error else 'NO_PACKETS' if self.packets else 'WAITING'
            return
        self.status = 'WAITING'
        if len(block['channels']) == self.stream.channels:
            self.last_sample = now
            self.values = list(block['channels'])
            for i, (_, _, _, c) in enumerate(self.values):
                if c:
                    self.clip_until[i] = now + CLIP_HOLD

    def snapshot(self, now=None, names=None):
        now = time.monotonic() if now is None else now
        fresh = self.last_update is not None and 0 <= now-self.last_update <= FRESH_FOR
        valid = fresh and self.last_sample is not None and 0 <= now-self.last_sample <= FRESH_FOR
        rows = []
        for i in range(self.stream.channels):
            peak = rms = hold = None
            full_scale = 0
            if not fresh:
                status = 'STALE'
            elif not valid:
                status = self.status
            else:
                p,r,h,c = self.values[i]
                peak,rms,hold = dbfs(p),dbfs(r),dbfs(h)
                full_scale = c
                status = ('CLIP' if now < self.clip_until[i] else
                          'SILENT' if p == -math.inf else 'LOW' if r < LOW_DBFS else 'SIGNAL')
            label = str(names[i]).strip()[:60] if names and i < len(names) else ''
            rows.append({'id':channel_id(self.stream,i), 'name':self.stream.name[:100],
                         'channel':i+1, 'label':label or f'CH {i+1}',
                         'source':'aes67_test_pcm' if self.stream.lab_only else 'aes67_pcm', 'status':status, 'fresh':fresh, 'sample_valid':bool(valid),
                         'peak_dbfs':peak, 'rms_dbfs':rms, 'hold_dbfs':hold,
                         'full_scale_samples':full_scale, 'packets':self.packets,
                         'sequence_gaps':self.gaps, 'rejected_packets':self.rejected})
        return rows

    def reset_peaks(self):
        self.clip_until = [0.] * self.stream.channels
        # Do not display stale hold values until the next real sample block.
        self.values = []
        self.last_sample = None
