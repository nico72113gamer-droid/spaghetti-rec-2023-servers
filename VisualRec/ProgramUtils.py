import subprocess
import socket
import datetime
import random
import string
import os

def getVersion():
    return 0.1

def getName():
    return "VisualRec 2021 Live"


# Configure secrets through environment variables; never commit webhook credentials.
discordWenhook = os.environ.get("DISCORD_WEBHOOK_URL", "")

def clearScreen():
    subprocess.run("cls", shell=True)

def getMyLocalIP():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('192.255.255.255', 1))
        ip = s.getsockname()[0]
    except:
        ip = '127.0.0.1'
    finally:
        s.close()
    return ip

def getCurrentTime():
  now = datetime.datetime.now()
  currentTime = now.isoformat()
  return currentTime

def setConsoleTitle(Text):
    subprocess.run(f"title {Text}", shell=True)

def webUrl():
    return "https://visualrec.github.io/2021-data/"

def URL():
    return "spaghrec2023.nico72113gamer.workers.dev"

def DataURL():
    return "spaghrec2023.nico72113gamer.workers.dev"

def randomString(length=30):
  string1 = ''
  for _ in range(length):
    string1 += random.choice(string.ascii_lowercase + string.digits)
  return string1