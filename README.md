# S.C.O.U.T.

**Servo-Controlled Observation Unit Tracker**

An AI-powered pan/tilt camera mount controlled by voice or text commands, using an Arduino and a local LLM. Features webcam vision support — S.C.O.U.T. can see and describe what's in front of the camera using a local Llama vision model.

## Hardware

- Arduino (Uno, Nano, etc.)
- 2x servo motors (pan on pin 9, tilt on pin 10)
- Pan/tilt bracket or mount
- USB webcam (for vision features)

## Setup

### Arduino

1. Open `scout.ino` in the Arduino IDE
2. Upload to your board

### Python

1. Install system dependencies (macOS):

```bash
brew install portaudio
```

2. Install Python packages:

```bash
pip install -r requirements.txt
```

3. Install and run [Ollama](https://ollama.com) with the llama3.2 model (and the vision model for webcam support):

```bash
ollama pull llama3.2
ollama pull llama3.2-vision
ollama serve
```

## Usage

```bash
python scout.py
```

### Options

| Flag             | Default                    | Description                  |
|------------------|----------------------------|------------------------------|
| `--port`         | `/dev/cu.usbmodem1101`     | Arduino serial port          |
| `--baud`         | `9600`                     | Serial baud rate             |
| `--ollama-host`  | `http://localhost:11434`   | Ollama server URL            |
| `--model`        | `llama3.2`                 | Ollama model ID              |
| `--voice`        | `Samantha`                 | macOS TTS voice name         |
| `--tts-rate`     | `180`                      | TTS speech rate (wpm)        |
| `--vision-model` | `llama3.2-vision`          | Ollama vision model ID       |
| `--camera`       | `0`                        | Webcam device index          |

Example with custom settings:

```bash
python scout.py --port /dev/ttyUSB0 --model llama3.1 --voice Zoe
```

### Text mode (default)

Type natural language commands at the `>` prompt:

- "look left", "look right", "look up", "look down"
- "look slightly left", "look slightly up", etc.
- "center" or "look center"
- "nod yes", "shake no"
- "what do you see?", "describe what's in front of you"
- "look left and tell me what's there"
- "find my coffee mug", "locate the red ball", "where is the cat?" (uses `locate_object` to scan the room)

### Voice mode

Type `v` to toggle voice mode on/off. When active:

- Speak commands into your microphone
- S.C.O.U.T. responds with text-to-speech
- Type `v` again to return to text mode

## Serial Protocol

The Arduino accepts the following serial commands:

| Command   | Description                     |
|-----------|---------------------------------|
| `P<angle>`| Move pan servo (0-180)          |
| `T<angle>`| Move tilt servo (0-180)         |
| `POS`     | Report current pan/tilt angles  |

## Servo Mapping

| Direction    | Pan Angle | Tilt Angle |
|--------------|-----------|------------|
| Full right   | 0         | —          |
| Center       | 90        | 20         |
| Full left    | 180       | —          |
| Full down    | —         | 0          |
| Full up      | —         | 40         |
