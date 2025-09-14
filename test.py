import os
from dotenv import load_dotenv

# Agar .env same folder me hai
load_dotenv()

print("OPENAI_API_KEY =", os.getenv("OPENAI_API_KEY"))
print("EXCHANGERATE_API_KEY =", os.getenv("EXCHANGERATE_API_KEY"))
print("OPENWEATHER_API_KEY =", os.getenv("OPENWEATHER_API_KEY"))
print("AMADEUS_CLIENT_ID =", os.getenv("AMADEUS_CLIENT_ID"))
