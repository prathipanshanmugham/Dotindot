"""The app's day is the day in India, so the tests' date.today() is too, whatever clock the machine keeps."""
import os
import time

os.environ["TZ"] = "Asia/Kolkata"
if hasattr(time, "tzset"):
    time.tzset()
