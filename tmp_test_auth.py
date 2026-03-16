import requests
import sys

base_url = "http://localhost:8000"

try:
    print("1. Testing Guest Login...")
    r1 = requests.post(f"{base_url}/auth/guest")
    print("Status:", r1.status_code)
    print("Response:", r1.json())
    guest_token = r1.json().get("access_token")
    
    print("\n2. Testing Registration...")
    r2 = requests.post(
        f"{base_url}/auth/register", 
        json={"email": "test@example.com", "password": "password123", "name": "Test User", "role": "technician"}
    )
    print("Status:", r2.status_code)
    try:
        print("Response:", r2.json())
    except:
        print("Response text:", r2.text)
        
    print("\n3. Testing Login...")
    r3 = requests.post(
        f"{base_url}/auth/login", 
        json={"email": "test@example.com", "password": "password123"}
    )
    print("Status:", r3.status_code)
    print("Response:", r3.json())
    token = r3.json().get("access_token")
    
    print("\n4. Testing Secured Endpoint (Chat List) with User Token...")
    headers = {"Authorization": f"Bearer {token}"}
    r4 = requests.get(f"{base_url}/chat/list", headers=headers)
    print("Status:", r4.status_code)

    print("\n5. Testing Admin Endpoint with User Token (Should Fail)...")
    r5 = requests.get(f"{base_url}/admin/get_documents", headers=headers)
    print("Status:", r5.status_code)
    
except Exception as e:
    print(f"Error: {e}")
    sys.exit(1)
