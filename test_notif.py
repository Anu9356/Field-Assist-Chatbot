import os
import sys

sys.path.append(os.getcwd())
from metadata.notifications import list_notifications

def test():
    """Quick manual test for notifications fetch."""
    try:
        notifications = list_notifications(recipient_id=1, role="technician")
        print("Success:", notifications)
    except Exception as e:
        print("Error:", e)

if __name__ == "__main__":
    test()
