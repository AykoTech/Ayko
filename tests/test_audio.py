"""Test manuale audio: python tests/test_audio.py

Non contiene test pytest: tutto il codice è dentro main(), quindi la
raccolta di pytest non apre mai il microfono.
"""

import sys


def main() -> int:
    import sounddevice as sd

    print("Audio Device Test")
    print("=" * 50)

    devices = sd.query_devices()
    print(f"\nFound {len(devices)} devices:\n")

    for i, device in enumerate(devices):
        print(f"[{i}] {device['name']}")
        print(f"    Input: {device['max_input_channels']}, Output: {device['max_output_channels']}")
        print()

    print("Testing microphone input...")
    try:
        duration = 3
        fs = 16000
        print(f"Recording for {duration} seconds...")
        recording = sd.rec(int(duration * fs), samplerate=fs, channels=1, dtype='float32')
        sd.wait()
        print("✓ Microphone working!")

        print("Playback test...")
        sd.play(recording, fs)
        sd.wait()
        print("✓ Speakers working!")
        return 0
    except Exception as e:
        print(f"✗ Error: {e}")
        print("Check System Preferences > Security & Privacy > Microphone")
        return 1


if __name__ == "__main__":
    sys.exit(main())
