from pymongo import MongoClient
from bson import ObjectId
import os
from dotenv import load_dotenv

load_dotenv()

# Connect to MongoDB
client = MongoClient(os.getenv('MONGODB_URI', 'mongodb://localhost:27017/'))
db = client[os.getenv('DATABASE_NAME', 'ac_lua_generator')]
users = db.users

# Enter your email here
YOUR_EMAIL = "sayrxperformance@gmail.com"  # CHANGE THIS TO YOUR EMAIL

# Find user by email
user = users.find_one({'email': YOUR_EMAIL})

if user:
    # Make admin
    result = users.update_one(
        {'_id': user['_id']},
        {'$set': {'role': 'admin'}}
    )
    
    if result.modified_count > 0:
        print(f"✅ Successfully made {YOUR_EMAIL} an admin!")
    else:
        print(f"⚠️ {YOUR_EMAIL} might already be an admin")
else:
    print(f"❌ User with email {YOUR_EMAIL} not found")

client.close()