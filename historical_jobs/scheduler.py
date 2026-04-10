import schedule
import time


def run_daily_refresh(job_function):
    """Run a scheduled job once daily at 02:00 server time."""

    schedule.every().day.at("02:00").do(job_function)

    while True:
        schedule.run_pending()
        time.sleep(60)
