import sys
import wave

import numpy as np

# Can be read off the spectrogram:
START = 1.0    # the first tone begins at 1.0 s
STEP = 0.08    # a new tone begins every 0.08 s
LIMIT = 1000   # tones sit at about 500 Hz and 1500 Hz; 1000 Hz is halfway

# 1. Load the samples.
with wave.open(sys.argv[1]) as w:
    rate = w.getframerate()
    samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)

# 2. Take one slice per tone and find its strongest frequency,
#    the same thing the spectrogram shows. Low tone = 0, high tone = 1.
size = int(rate * STEP)
bits = ""
for i in range(int(rate * START), len(samples) - size + 1, size):
    spectrum = abs(np.fft.rfft(samples[i:i + size]))
    frequency = spectrum.argmax() * rate / size
    bits += "1" if frequency > LIMIT else "0"
print(len(bits), "bits")
print(bits)

# 3. Lay the bits out like the Arecibo message: 1679 bits = 23 columns x 73 rows.
WIDTH = 23
rows = [bits[i:i + WIDTH] for i in range(0, len(bits), WIDTH)]
for row in rows:
    print(row.replace("1", "#").replace("0", " "))

