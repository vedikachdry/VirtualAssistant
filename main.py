# -*- coding: utf-8 -*-
"""
FINAL UNIVERSAL ASSISTANT (Vedika)
- Fancy, non-blocking popups (Battery, Time, Date, Weather, Calendar, Animate Name)
- Battery popup has animated progress bar (others are clean, text-only)
- YouTube play (Selenium), Instagram open, WhatsApp Web open, **LinkedIn open**
- Offline answers, GK, Joke, Wikipedia, Online fallback
- Speech loop runs in background thread; ALL Tk popups are scheduled on main thread via root.after()
- Duplicate popups & double greeting prevented
- Works on Python 3.11+ (tested logic); ensure dependencies installed
"""

import sys
import os
import time
import random
import datetime
import calendar
import threading
import requests
import webbrowser
from urllib.parse import quote_plus  # ✅ for safe Google fallback

import tkinter as tk
from tkinter import ttk

import speech_recognition as sr
import pyttsx3
import wikipedia
import pyjokes
import psutil

# Selenium (for YouTube; optional but included)
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager


# ============= TTS (pyttsx3) =============
engine = pyttsx3.init()
voices = engine.getProperty("voices")
if voices:
    try:
        # female-ish voice often at index 1 (may vary per system)
        engine.setProperty("voice", voices[1].id)
    except Exception:
        pass
engine.setProperty("rate", 175)

tts_lock = threading.Lock()  # make speak calls serial to avoid overlap

def speak(text: str):
    print(f"Assistant: {text}")
    with tts_lock:
        engine.say(text)
        engine.runAndWait()


# ============= Tk root (must be on main thread) =============
root = tk.Tk()
root.withdraw()  # hide main window

# keep a top-left position for popups (you can tweak)
POPUP_XY = "+100+100"

# ============= Greeting (once) =============
greet_done = False
def wish_me_once():
    global greet_done
    if greet_done:
        return
    greet_done = True
    hour = datetime.datetime.now().hour
    current_time = datetime.datetime.now().strftime("%I:%M %p")
    if 0 <= hour < 12:
        speak(f"Good morning, My Lady Boss. It's {current_time} and your empire awaits.")
    elif 12 <= hour < 18:
        speak(f"Good afternoon, My Lady Boss. It's {current_time}, time to conquer the world.")
    else:
        speak(f"Good evening, My Lady Boss. It's {current_time}, the stars are ready to align for you.")
    speak("How can I assist you today?")


# ============= Simple offline answers & GK =============
offline_answers = {
    "what is your name": ["I am your virtual assistant, created by Vedika.", "You can call me Vedika's assistant."],
    "who created you": ["I was developed by Vedika using Python."],
    "how are you": ["I'm doing great! How about you?", "Feeling fantastic, thanks for asking!"],
    "hello": ["Hello! How can I help you today?"],
    "good morning": ["Good morning! Have a wonderful day ahead!"],
    "good night": ["Good night! Sleep well and sweet dreams."],
    "aap ka naam kya hai": ["Mera naam Vedika ka assistant hai."],
    "aap kaun hain": ["Main ek virtual assistant hoon jo Vedika ne banaya hai."],
    "kaise ho": ["Main bilkul theek hoon, aap kaise hain?"],
}

gk_questions = [
    {"question": "who is the president of india", "answer": "Droupadi Murmu"},
    {"question": "what is the capital of france", "answer": "Paris"},
    {"question": "which planet is known as the red planet", "answer": "Mars"},
    {"question": "what is the largest mammal", "answer": "Blue Whale"},
]

def get_offline_answer(q: str):
    ql = q.lower().strip()
    for key in offline_answers:
        if key in ql:
            return random.choice(offline_answers[key])
    for item in gk_questions:
        if item["question"] in ql:
            return item["answer"]
    return None


# ============= Popup de-dup flags =============
popup_flags = {
    "battery": False,
    "time": False,
    "date": False,
    "weather": False,
    "calendar": False,
    "name": False,
}

def set_flag(name, val):
    popup_flags[name] = val

#test
# ============= Popup helpers (must run on main thread!) =============
def schedule_on_ui(fn, *args, **kwargs):
    """Safely schedule any popup/ui creation on Tk main thread."""
    root.after(0, lambda: fn(*args, **kwargs))

def close_popup_and_clear_flag(toplevel: tk.Toplevel, flag_key: str, delay_ms: int = 3000):
    """Auto close a popup after delay and clear its duplication flag."""
    def _close():
        try:
            if toplevel.winfo_exists():
                toplevel.destroy()
        finally:
            set_flag(flag_key, False)
    toplevel.after(delay_ms, _close)

def create_typing_popup(title, bg, text, font=("Helvetica", 24, "bold"),
                        w=460, h=160, flag_key=None, stay_ms=2500):
    """Simple typing animation popup (text-only)."""
    top = tk.Toplevel(root)
    top.title(title)
    top.configure(bg=bg)
    try:
        top.attributes("-topmost", True)
    except Exception:
        pass
    top.geometry(f"{w}x{h}{POPUP_XY}")

    lbl = tk.Label(top, text="", font=font, fg="white", bg=bg, justify="center", wraplength=w-40)
    lbl.pack(expand=True, padx=20, pady=20)

    def type_step(i=0):
        if i <= len(text):
            lbl.config(text=text[:i])
            top.after(30, type_step, i + 1)
        else:
            close_popup_and_clear_flag(top, flag_key, stay_ms)

    type_step()
    return top


# ============= Individual popups (UI runs only via schedule_on_ui) =============
def ui_battery_popup():
    if popup_flags["battery"]:
        return
    set_flag("battery", True)

    battery = psutil.sensors_battery()
    if not battery:
        speak("Sorry, I cannot fetch the battery status on this device.")
        set_flag("battery", False)
        return

    percent = battery.percent
    charging = battery.power_plugged
    status = "charging" if charging else "not charging"
    speak(f"My Lady Boss, the battery is at {percent}% and it is {status}.")
    if percent < 30 and not charging:
        speak("Warning! Battery is critically low. Please plug in the charger.")

    # Build popup
    top = tk.Toplevel(root)
    top.title("🔋 Battery Status")
    top.configure(bg="black")
    try:
        top.attributes("-topmost", True)
    except Exception:
        pass
    top.geometry(f"440x220{POPUP_XY}")

    lbl = tk.Label(top, text=f"Battery: {percent}%", font=("Helvetica", 32, "bold"),
                   fg="lime", bg="black")
    lbl.pack(pady=16)

    # Canvas progress bar (animated)
    canvas = tk.Canvas(top, width=360, height=42, bg="gray20", highlightthickness=0)
    canvas.pack(pady=8)
    bar = canvas.create_rectangle(0, 0, 0, 42, fill="lime")

    color = "lime" if percent > 50 else ("yellow" if percent > 30 else "red")

    def animate_bar(px=0, target=int(percent * 3.6)):
        # 360px represents 100%
        if px <= target:
            canvas.coords(bar, 0, 0, px, 42)
            canvas.itemconfig(bar, fill=color)
            top.after(8, animate_bar, px + 4, target)
        else:
            close_popup_and_clear_flag(top, "battery", 2800)

    animate_bar()


def ui_time_popup():
    if popup_flags["time"]:
        return
    set_flag("time", True)
    now = datetime.datetime.now().strftime("%I:%M:%S %p")
    speak(f"The current time is {now}")
    create_typing_popup("⏰ Current Time", "midnight blue", now, font=("Digital-7", 46, "bold"),
                        w=460, h=160, flag_key="time", stay_ms=2500)


def ui_date_popup():
    if popup_flags["date"]:
        return
    set_flag("date", True)
    now = datetime.datetime.now().strftime("%A, %d %B %Y")
    speak(f"Today's date is {now}")
    create_typing_popup("📅 Today's Date", "darkgreen", now, font=("Helvetica", 28, "bold"),
                        w=560, h=180, flag_key="date", stay_ms=2700)


def ui_weather_popup(city="Moradabad"):
    if popup_flags["weather"]:
        return
    set_flag("weather", True)
    weather_text = ""
    try:
        # Simple, fast endpoint; no key needed
        # e.g., "Moradabad: Partly cloudy +33°C"
        weather_text = requests.get(f"https://wttr.in/{city}?format=3", timeout=6).text.strip()
        speak(f"The weather in {city} is: {weather_text}")
    except Exception:
        weather_text = f"{city}: Weather unavailable right now"
        speak("Sorry, I couldn't fetch the weather right now.")

    create_typing_popup(f"🌤 Weather in {city}", "darkorange", weather_text,
                        font=("Helvetica", 22, "bold"),
                        w=520, h=160, flag_key="weather", stay_ms=2800)


def ui_calendar_popup():
    if popup_flags["calendar"]:
        return
    set_flag("calendar", True)
    now = datetime.datetime.now()
    year, month = now.year, now.month
    cal_text = calendar.month(year, month)
    speak(f"Here is the calendar for {calendar.month_name[month]} {year}")

    top = tk.Toplevel(root)
    top.title("📅 Calendar")
    top.configure(bg="darkviolet")
    try:
        top.attributes("-topmost", True)
    except Exception:
        pass
    top.geometry(f"560x420{POPUP_XY}")

    lbl = tk.Label(top, text=cal_text, font=("Courier", 16, "bold"),
                   fg="white", bg="darkviolet", justify="left")
    lbl.pack(padx=20, pady=20, expand=True)

    close_popup_and_clear_flag(top, "calendar", 5200)


def ui_name_popup(name="Vedika"):
    if popup_flags["name"]:
        return
    set_flag("name", True)

    top = tk.Toplevel(root)
    top.title("✨ Name Animation")
    top.configure(bg="purple")
    try:
        top.attributes("-topmost", True)
    except Exception:
        pass
    top.geometry(f"480x180{POPUP_XY}")

    lbl = tk.Label(top, text="", font=("Helvetica", 40, "bold"), fg="white", bg="purple")
    lbl.pack(padx=20, pady=24, expand=True)

    text = name
    def animate(i=0):
        if i <= len(text):
            lbl.config(text=text[:i])
            top.after(120, animate, i + 1)
        else:
            close_popup_and_clear_flag(top, "name", 1400)

    animate()


# ============= Non-UI tasks (can be threaded) =============
def play_song_on_youtube(song_name: str):
    if not song_name:
        speak("Please tell me the song name to play.")
        return
    try:
        speak(f"Playing {song_name} on YouTube.")
        search_query = song_name.replace(" ", "+")
        url = f"https://www.youtube.com/results?search_query={search_query}"

        options = webdriver.ChromeOptions()
        options.add_argument("--start-maximized")
        options.add_argument("--disable-notifications")
        options.add_argument("--autoplay-policy=no-user-gesture-required")
        # Comment next line if you don't want the console messages
        driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)

        driver.get(url)
        try:
            first_video = WebDriverWait(driver, 12).until(
                EC.element_to_be_clickable((By.XPATH, '(//a[@id="video-title"])[1]'))
            )
            driver.execute_script("arguments[0].click();", first_video)
            speak("Your song is playing now!")
        except Exception:
            speak("Sorry, I couldn't play the song automatically.")
    except Exception:
        speak("YouTube is not available at the moment.")


def open_instagram(username: str = ""):
    url = f"https://www.instagram.com/{username.strip()}/" if username.strip() else "https://www.instagram.com/"
    webbrowser.open(url)
    speak("Instagram opened.")


def open_whatsapp():
    webbrowser.open("https://web.whatsapp.com/")
    speak("WhatsApp Web opened. Scan QR code if not logged in.")

def open_linkedin():
    # ✅ Vedika's LinkedIn
    webbrowser.open("https://www.linkedin.com/in/ms-vedika-286186314")
    speak("Opening your LinkedIn profile, My Lady Boss.")


# ============= Command processing (NO Tk calls directly here!) =============
def process_query(query: str):
    if not query:
        return

    q = query.lower().strip()

    # Quick offline answers
    off = get_offline_answer(q)
    if off:
        speak(off)
        return

    # Battery
    if "battery" in q or "charge" in q:
        schedule_on_ui(ui_battery_popup)
        return

    # Time
    if "time" in q or "what is the timing" in q or "current time" in q:
        schedule_on_ui(ui_time_popup)
        return

    # Date
    if "date" in q or "today's date" in q or "what is the date" in q:
        schedule_on_ui(ui_date_popup)
        return

    # Calendar
    if "calendar" in q or "show calendar" in q:
        schedule_on_ui(ui_calendar_popup)
        return

    # Weather
    if "weather" in q:
        # try to detect "weather in <city>"
        city = "Moradabad"
        tokens = q.split()
        if "in" in tokens:
            idx = tokens.index("in")
            if idx + 1 < len(tokens):
                city = tokens[idx + 1]
        schedule_on_ui(ui_weather_popup, city)
        return

    # Animate name
    if "animate my name" in q or "name animation" in q:
        speak("Animating your name, My Lady Boss!")
        schedule_on_ui(ui_name_popup, "Vedika")
        return

    # Wikipedia
    if "wikipedia" in q:
        topic = q.replace("wikipedia", "").strip()
        if not topic:
            speak("What should I search on Wikipedia?")
            return
        speak("Searching Wikipedia...")
        try:
            result = wikipedia.summary(topic, sentences=2)
            speak("According to Wikipedia.")
            speak(result)
        except Exception:
            speak("Sorry, I couldn't find information on that.")
        return

    # Joke
    if "joke" in q:
        try:
            joke = pyjokes.get_joke()
        except Exception:
            joke = "I wanted to tell you a construction joke, but I'm still working on it."
        speak(joke)
        return

    # YouTube play
    if "play song" in q or "play music" in q or q.startswith("play "):
        song = q.replace("play song", "").replace("play music", "").strip()
        if song.startswith("play "):
            song = song[5:].strip()
        threading.Thread(target=play_song_on_youtube, args=(song,), daemon=True).start()
        return

    # Instagram
    if "open instagram" in q:
        username = q.replace("open instagram", "").strip()
        threading.Thread(target=open_instagram, args=(username,), daemon=True).start()
        return

    # WhatsApp
    if "open whatsapp" in q or "whatsapp web" in q:
        threading.Thread(target=open_whatsapp, daemon=True).start()
        return

    # ✅ LinkedIn
    if "open linkedin" in q or "linkedin" in q:
        threading.Thread(target=open_linkedin, daemon=True).start()
        return

    # Exit
    if q in ("exit", "quit", "stop", "shutdown"):
        speak("Shutting down. Have a majestic day, My Lady Boss.")
        try:
            root.destroy()
        except Exception:
            pass
        sys.exit(0)

    # Fallback search ✅ fixed
    speak("Let me search that online for you.")
    webbrowser.open(f"https://www.google.com/search?q={quote_plus(query)}")


# ============= Voice listening loop (background thread) =============
def listen_loop():
    r = sr.Recognizer()
    with sr.Microphone() as source:
        r.energy_threshold = 300
        r.dynamic_energy_adjustment_ratio = 1.5
        r.adjust_for_ambient_noise(source, duration=1)

    while True:
        try:
            with sr.Microphone() as source:
                print("Listening...")
                audio = r.listen(source, timeout=6, phrase_time_limit=8)
            print("Recognizing...")
            query = r.recognize_google(audio, language="en-IN")
            print(f"You said: {query}")
            process_query(query)
        except sr.WaitTimeoutError:
            # no speech; continue listening
            continue
        except sr.UnknownValueError:
            print("Sorry, I did not get that.")
            continue
        except Exception as e:
            print("Recognizer error:", e)
            time.sleep(0.5)


# ============= Main =============
if __name__ == "__main__":
    # greet once (TTS)
    threading.Thread(target=wish_me_once, daemon=True).start()
    # start listening in background
    threading.Thread(target=listen_loop, daemon=True).start()
    # run UI mainloop on main thread
    root.mainloop()
