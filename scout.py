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


def _capture_image_b64() -> str:
    """Capture an image from the webcam and return it as base64.

    Returns the base64-encoded image, or raises an exception on error.
    """
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        raise RuntimeError("Could not open webcam.")

    ret, frame = cap.read()
    cap.release()

    if not ret:
        raise RuntimeError("Failed to capture frame from webcam.")

    _, buf = cv2.imencode(".jpg", frame)
    return base64.b64encode(buf).decode("utf-8")


def _query_vision_model(question: str, image_b64: str) -> str:
    """Query the vision model with a question and image."""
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


@tool
def describe_view(question: str) -> str:
    """Capture an image from the webcam and analyze it using a vision model.

    Use this tool when the user asks what you can see, what's in front of you,
    to describe the scene, identify objects, read text, or anything that requires
    looking through the camera. Pass the user's question or a relevant prompt as
    the question parameter so the vision model knows what to focus on.
    """
    try:
        image_b64 = _capture_image_b64()
    except RuntimeError as e:
        return f"Error: {e}"
    return _query_vision_model(question, image_b64)


# Direction configurations for find_object scanning
# Each tuple is (direction_name, pan_command, tilt_command)
_SCAN_DIRECTIONS = [
    ("center", "P90", "T20"),
    ("left", "P180", "T20"),
    ("right", "P0", "T20"),
    ("up", "P90", "T40"),
    ("down", "P90", "T0"),
    ("up-left", "P180", "T40"),
    ("up-right", "P0", "T40"),
    ("down-left", "P180", "T0"),
    ("down-right", "P0", "T0"),
]

SCAN_SETTLE_DELAY = 0.3  # seconds to wait after moving before capturing


@tool
def find_object(object_name: str) -> str:
    """Scan different directions to find a specific object.

    Use this tool when the user asks you to find, locate, or search for something.
    The camera will look in multiple directions (center, left, right, up, down, and
    diagonal positions) and check each view for the specified object.

    Args:
        object_name: The name of the object to search for (e.g. "red cup", "book", "person").

    Returns:
        A message indicating where the object was found, or that it wasn't found.
    """
    prompt = (
        f"Is there a {object_name} visible in this image? "
        f"Answer with YES or NO first, then briefly explain what you see."
    )

    for direction_name, pan_cmd, tilt_cmd in _SCAN_DIRECTIONS:
        send_command(pan_cmd)
        send_command(tilt_cmd)
        time.sleep(SCAN_SETTLE_DELAY)

        try:
            image_b64 = _capture_image_b64()
        except RuntimeError as e:
            return f"Error while scanning {direction_name}: {e}"

        response = _query_vision_model(prompt, image_b64)

        # Check if the response indicates the object was found
        response_lower = response.lower()
        if response_lower.startswith("yes"):
            # Return to center after finding the object
            return f"Found {object_name} when looking {direction_name}. {response}"

    # Object not found in any direction - return to center
    send_command("P90")
    send_command("T20")
    return f"Could not find {object_name} after scanning all directions."


ALL_TOOLS = [
    look_left, look_right, look_up, look_down, look_center,
    look_slightly_left, look_slightly_right, look_slightly_up, look_slightly_down,
    nod_yes, shake_no, get_position, describe_view, find_object,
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
- find_object — scan all directions to locate a specific object

You can call multiple tools in sequence to combine movements (e.g. look left then look up).
You can also look in a direction and then use describe_view to see what's there.

When the user asks you to look at something, describe the scene, identify objects, read text,
or anything that requires visual perception, use the describe_view tool. Pass the user's
question as the question parameter so the vision model knows what to focus on.

When the user asks you to find, locate, or search for something, use the find_object tool.
It will automatically scan multiple directions (center, left, right, up, down, and diagonals)
and report where the object was found.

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
