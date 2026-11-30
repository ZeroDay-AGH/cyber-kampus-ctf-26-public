# Messages From The Stars - writeup

1. The spectrogram of `signal.wav` shows separate tones at two pitches: 500 Hz and 1500 Hz.
2. The signal can be connected to the [Arecibo Message](https://en.wikipedia.org/wiki/Arecibo_message), either from the WAV metadata with `Artist: Frank Drake`, the author of the 1974 Arecibo message or the distinctive length of 1679 bits.
3. The tones in the recording need to be converted to bits. The lower tones should be read as 0s and higher tones as 1s. It can be done by hand, but considering the length of the signal the intended way is to script it.
4. The bits should be arranged in the same way as the original Arecibo message. Arranging them in rows of 23 gives an image with text rotated 90 degrees clockwise.

The image turned 90 degrees counter-clockwise:

![Decoded message, rotated to read](images/message_rotated.png)


