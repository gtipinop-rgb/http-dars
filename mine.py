import os
from dotenv import load_dotenv
from requests import get

load_dotenv()
kalit = os.getenv("API_KEY")

print("Kalit bor-yo'qligi:", bool(kalit), "| Uzunligi:", len(kalit) if kalit else 0)

url = "https://api.openweathermap.org/data/2.5/weather"
parameter = {"q": "Tashkent", "appid": kalit, "units": "metric"}

request = get(url, params=parameter, timeout=10)
print("Status:", request.status_code)
print("Javob:", request.json())