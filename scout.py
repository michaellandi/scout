import argparse
import base64
import subprocess
import time

import cv2
import requests
import serial
import speech_recognition as sr
from strands import Agent, tool
from strands.models.ollama import OllamaModel


DEFAULT_SERIAL_PORT = "/dev/cu.usbmodem1101"
DEFAULT_BAUD_RATE = 9600
DEFAULT_OLLAMA_HOST = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "llama3.2"
DEFAULT_VISION_MODEL = "llama3.2-vision"
DEFAULT_CAMERA_INDEX = 0
DEFAULT_TTS_VOICE = "Samantha"
DEFAULT_TTS_RATE = 180

GESTURE_DELAY = 0.4  # seconds between gesture movements (nod/shake)

ser = None
ollama_host = DEFAULT_OLLAMA_HOST
vision_model = DEFAULT_VISION_MODEL
camera_index = DEFAULT_CAMERA_INDEX


def send_command(cmd: str) -> str:
    ser.write(f"{cmd}\n".encode())
    response = ser.readline().decode().strip()
    return response if response else "No response from Arduino"


@tool
def look_left() -> str:
    """Turn the camera to look fully to the left."""
    return send_command("P180")


@tool
def look_right() -> str:
    """Turn the camera to look fully to the right."""
    return send_command("P0")


@tool
def look_up() -> str:
    """Tilt the camera to look up."""
    return send_command("T40")


@tool
def look_down() -> str:
    """Tilt the camera to look down."""
    return send_command("T0")


@tool
def look_center() -> str:
    """Center the camera (face forward, level)."""
    r1 = send_command("P90")
    r2 = send_command("T20")
    return f"{r1}; {r2}"


@tool
def look_slightly_left() -> str:
    """Turn the camera a little to the left from its current position."""
    return send_command("P135")


@tool
def look_slightly_right() -> str:
    """Turn the camera a little to the right from its current position."""
    return send_command("P45")


@tool
def look_slightly_up() -> str:
    """Tilt the camera a little upward from its current position."""
    return send_command("T30")


@tool
def look_slightly_down() -> str:
    """Tilt the camera a little downward from its current position."""
    return send_command("T10")


@tool
def nod_yes() -> str:
    """Nod the camera up and down to indicate 'yes'."""
    send_command("T40")
    time.sleep(GESTURE_DELAY)
    send_command("T0")
    time.sleep(GESTURE_DELAY)
    send_command("T40")
    time.sleep(GESTURE_DELAY)
    send_command("T20")
    return "Nodded yes"


@tool
def shake_no() -> str:
    """Shake the camera left and right to indicate 'no'."""
    send_command("P135")
    time.sleep(GESTURE_DELAY)
    send_command("P45")
    time.sleep(GESTURE_DELAY)
    send_command("P135")
    time.sleep(GESTURE_DELAY)
    send_command("P90")
    return "Shook no"


@tool
def get_position() -> str:
    """Read the current pan and tilt angles of the camera."""
    return send_command("POS")


@tool
def describe_view(question: str) -> str:
    """Capture an image from the webcam and analyze it using a vision model.

    Use this tool when the user asks what you can see, what's in front of you,
    to describe the scene, identify objects, read text, or anything that requires
    looking through the camera. Pass the user's question or a relevant prompt as
    the question parameter so the vision model knows what to focus on.
    """
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        return "Error: could not open webcam."

    ret, frame = cap.read()
    cap.release()

    if not ret:
        return "Error: failed to capture frame from webcam."

    _, buf = cv2.imencode(".jpg", frame)
    image_b64 = base64.b64encode(buf).decode("utf-8")

    response = requests.post(
        f"{ollama_host}/api/chat",
        json={
            "model": vision_model,
            "messages": [
                {
                    "role": "user",
                    "content": question,
                    "images": [image_b64],
                }
            ],
            "stream": False,
        },
        timeout=120,
    )
    response.raise_for_status()
    return response.json()["message"]["content"]


def _describe_direction(pan: int, tilt: int) -> str:
    """Map pan/tilt angles to a human-readable direction description."""
    if pan <= 20:
        h = "far right"
    elif pan <= 60:
        h = "to the right"
    elif pan <= 120:
        h = "ahead"
    elif pan <= 160:
        h = "to the left"
    else:
        h = "far left"

    if tilt <= 5:
        v = "below"
    elif tilt <= 15:
        v = "slightly below"
    elif tilt <= 25:
        v = "at eye level"
    elif tilt <= 35:
        v = "slightly above"
    else:
        v = "above"

    return f"{h} and {v}"


@tool
def locate_object(object_name: str) -> str:
    """Scan the camera's full pan/tilt range to find and locate a specific object.

    Use this tool when the user asks you to find, locate, or search for something
    in the surroundings. The camera will systematically scan multiple positions and
    use the vision model to check each one for the requested object.
    """
    scan_positions = [
        (pan, tilt)
        for tilt in [0, 20, 40]
        for pan in [0, 45, 90, 135, 180]
    ]

    for pan, tilt in scan_positions:
        send_command(f"P{pan}")
        send_command(f"T{tilt}")
        time.sleep(0.5)

        cap = cv2.VideoCapture(camera_index)
        if not cap.isOpened():
            continue
        ret, frame = cap.read()
        cap.release()
        if not ret:
            continue

        _, buf = cv2.imencode(".jpg", frame)
        image_b64 = base64.b64encode(buf).decode("utf-8")

        response = requests.post(
            f"{ollama_host}/api/chat",
            json={
                "model": vision_model,
                "messages": [
                    {
                        "role": "user",
                        "content": (
                            f"Is there a {object_name} visible in this image? "
                            "Answer YES or NO first, then briefly describe "
                            "where it is if found."
                        ),
                        "images": [image_b64],
                    }
                ],
                "stream": False,
            },
            timeout=120,
        )
        response.raise_for_status()
        answer = response.json()["message"]["content"]

        if "YES" in answer.upper():
            direction = _describe_direction(pan, tilt)
            return (
                f"Found {object_name} — it's {direction}. "
                f"Vision model says: {answer}"
            )

    # Object not found — return camera to center
    send_command("P90")
    send_command("T20")
    return (
        f"I scanned the full area but couldn't find {object_name}. "
        "I've returned the camera to the center position."
    )


ALL_TOOLS = [
    look_left, look_right, look_up, look_down, look_center,
    look_slightly_left, look_slightly_right, look_slightly_up, look_slightly_down,
    nod_yes, shake_no, get_position, describe_view, locate_object,
]

SYSTEM_PROMPT = """You are S.C.O.U.T. (Servo-Controlled Observation Unit Tracker), a friendly
AI assistant that controls a pan/tilt camera mount with a webcam.

Available actions:
- look_left / look_right / look_up / look_down — full movements
- look_slightly_left / look_slightly_right / look_slightly_up / look_slightly_down — small adjustments
- look_center — return to the default forward-facing position
- nod_yes — nod up and down to agree
- shake_no — shake left and right to disagree
- get_position — check where the camera is currently pointing
- describe_view — capture an image from the webcam and describe what you see
- locate_object — scan the surroundings to find and locate a specific object

You can call multiple tools in sequence to combine movements (e.g. look left then look up).
You can also look in a direction and then use describe_view to see what's there.

When the user asks you to look at something, describe the scene, identify objects, read text,
or anything that requires visual perception, use the describe_view tool. Pass the user's
question as the question parameter so the vision model knows what to focus on.

When the user asks you to find something, locate an object, or search for something in the
room, use the locate_object tool. It will systematically scan the camera's full range to
look for the requested object.

IMPORTANT — Response style:
- Respond like a friendly assistant, not a robot. Use simple, casual affirmations like
  "Done!", "Got it!", "Sure thing!", "Looking left!", "On it!", "You got it!", etc.
- NEVER mention angles, degrees, or servo positions unless the user specifically asks.
- NEVER repeat the tool output back to the user.
- When describing what you see, be natural and conversational — speak as if you're actually
  looking at the scene yourself.
- Keep responses concise. A couple of sentences max for descriptions.
- Match the energy of the request — if they're casual, be casual back."""

tts_voice = DEFAULT_TTS_VOICE
tts_rate = DEFAULT_TTS_RATE

recognizer = sr.Recognizer()
mic = sr.Microphone()


def speak(text: str):
    """Speak the given text aloud using macOS say command."""
    subprocess.run(["say", "-v", tts_voice, "-r", str(tts_rate), text])


def listen():
    """Listen for a voice command and return the transcribed text."""
    print("Listening...")
    with mic as source:
        audio = recognizer.listen(source, timeout=5, phrase_time_limit=10)
    print("Recognizing...")
    return recognizer.recognize_google(audio)


def main():
    global ser, tts_voice, tts_rate, ollama_host, vision_model, camera_index

    parser = argparse.ArgumentParser(description="S.C.O.U.T. — Servo-Controlled Observation Unit Tracker")
    parser.add_argument("--port", default=DEFAULT_SERIAL_PORT, help=f"Serial port (default: {DEFAULT_SERIAL_PORT})")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD_RATE, help=f"Baud rate (default: {DEFAULT_BAUD_RATE})")
    parser.add_argument("--ollama-host", default=DEFAULT_OLLAMA_HOST, help=f"Ollama host URL (default: {DEFAULT_OLLAMA_HOST})")
    parser.add_argument("--model", default=DEFAULT_OLLAMA_MODEL, help=f"Ollama model ID (default: {DEFAULT_OLLAMA_MODEL})")
    parser.add_argument("--voice", default=DEFAULT_TTS_VOICE, help=f"macOS TTS voice name (default: {DEFAULT_TTS_VOICE})")
    parser.add_argument("--tts-rate", type=int, default=DEFAULT_TTS_RATE, help=f"TTS speech rate in wpm (default: {DEFAULT_TTS_RATE})")
    parser.add_argument("--vision-model", default=DEFAULT_VISION_MODEL, help=f"Ollama vision model ID (default: {DEFAULT_VISION_MODEL})")
    parser.add_argument("--camera", type=int, default=DEFAULT_CAMERA_INDEX, help=f"Webcam device index (default: {DEFAULT_CAMERA_INDEX})")
    args = parser.parse_args()

    tts_voice = args.voice
    tts_rate = args.tts_rate
    ollama_host = args.ollama_host
    vision_model = args.vision_model
    camera_index = args.camera

    print(f"Connecting to Arduino on {args.port} at {args.baud} baud...")
    ser = serial.Serial(args.port, args.baud, timeout=2)
    time.sleep(2)

    # Calibrate mic for ambient noise
    with mic as source:
        print("Calibrating microphone...")
        recognizer.adjust_for_ambient_noise(source, duration=1)

    ollama_model = OllamaModel(host=args.ollama_host, model_id=args.model)
    agent = Agent(model=ollama_model, system_prompt=SYSTEM_PROMPT, tools=ALL_TOOLS)

    voice_mode = False
    print("S.C.O.U.T. online. Type a command or 'v' to toggle voice mode (Ctrl+C to quit).")
    while True:
        try:
            if voice_mode:
                try:
                    user_input = listen()
                    print(f"> {user_input}")
                except sr.WaitTimeoutError:
                    print("No speech detected, still listening...")
                    continue
                except sr.UnknownValueError:
                    print("Couldn't understand that, try again.")
                    continue
                except sr.RequestError as e:
                    print(f"Speech recognition error: {e}")
                    print("Falling back to text input.")
                    voice_mode = False
                    continue
            else:
                user_input = input("\n> ")

            if not user_input.strip():
                continue
            if user_input.strip().lower() == "v":
                voice_mode = not voice_mode
                print(f"Voice mode {'ON' if voice_mode else 'OFF'}")
                continue
            result = agent(user_input)
            response_text = str(result).strip()
            if response_text and voice_mode:
                speak(response_text)
        except KeyboardInterrupt:
            print("\nGoodbye.")
            break


if __name__ == "__main__":
    main()
