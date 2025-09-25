import os
from pymongo import MongoClient
from datetime import datetime, timedelta
import bcrypt
from dotenv import load_dotenv

load_dotenv()


class Database:
    def __init__(self):
        self.client = MongoClient(
            os.getenv("MONGODB_URI", "mongodb://localhost:27017/")
        )
        self.db = self.client[os.getenv("DATABASE_NAME", "ac_lua_generator")]
        self.users = self.db.users
        self.usage = self.db.usage
        self.subscriptions = self.db.subscriptions
        # Add community collections
        self.community_posts = self.db.community_posts
        self.community_likes = self.db.community_likes

    def create_user(self, email, password, name, ip_address=None):
        """Create a new user with IP tracking"""
        # Check if user exists
        if self.users.find_one({"email": email}):
            return None, "User already exists"
        
        # Check for multiple accounts from same IP (last 24 hours)
        if ip_address:
            recent_registrations = self.users.count_documents({
                "ip_address": ip_address,
                "created_at": {"$gte": datetime.utcnow() - timedelta(hours=24)}
            })
            
            if recent_registrations >= 3:
                return None, "Too many accounts created from this location"

        # Hash password
        hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())

        # Create user document
        user = {
            "email": email,
            "password": hashed,
            "name": name,
            "plan": "free",
            "role": "user",  # Default role
            "created_at": datetime.utcnow(),
            "usage_count": 0,
            "last_reset": datetime.utcnow(),
            "stripe_customer_id": None,
            "subscription_id": None,
            "subscription_end": None,
            "ip_address": ip_address  # Track IP
        }

        result = self.users.insert_one(user)
        user["_id"] = str(result.inserted_id)
        del user["password"]
        if "ip_address" in user:
            del user["ip_address"]  # Don't return IP in response

        return user, None

    def authenticate_user(self, email, password):
        """Authenticate a user"""
        user = self.users.find_one({"email": email})

        if not user:
            return None, "User not found"

        if not bcrypt.checkpw(password.encode("utf-8"), user["password"]):
            return None, "Invalid password"

        # Remove password from user object
        user["_id"] = str(user["_id"])
        del user["password"]
        
        # Add is_admin field AFTER confirming user exists
        user["is_admin"] = user.get("role") == "admin"

        return user, None

    def get_user(self, user_id):
        """Get user by ID"""
        from bson import ObjectId

        user = self.users.find_one({"_id": ObjectId(user_id)})
        if user:
            user["_id"] = str(user["_id"])
            if "password" in user:
                del user["password"]
            # Add is_admin field AFTER confirming user exists
            user["is_admin"] = user.get("role") == "admin"
        return user

    def get_user_by_email(self, email):
        """Get user by email"""
        user = self.users.find_one({"email": email})
        if user:
            user["_id"] = str(user["_id"])
            if "password" in user:
                del user["password"]
        return user

    def update_user_plan(
        self, user_id, plan, subscription_id=None, subscription_end=None
    ):
        """Update user's subscription plan"""
        from bson import ObjectId

        update_data = {
            "plan": plan,
            "subscription_id": subscription_id,
            "updated_at": datetime.utcnow(),
        }

        if subscription_end:
            update_data["subscription_end"] = subscription_end

        self.users.update_one({"_id": ObjectId(user_id)}, {"$set": update_data})

    def check_usage_limit(self, user_id):
        """Check if user has exceeded usage limit"""
        from bson import ObjectId

        user = self.users.find_one({"_id": ObjectId(user_id)})

        if not user:
            return False, "User not found"

        # Unlimited for paid plans
        if user["plan"] in ["monthly", "yearly"]:
            return True, None

        # Free plan: 3 uses per 6 hours
        now = datetime.utcnow()
        six_hours_ago = now - timedelta(hours=6)

        # Check if we need to reset the counter
        if user.get("last_reset", now) < six_hours_ago:
            self.users.update_one(
                {"_id": ObjectId(user_id)},
                {"$set": {"usage_count": 0, "last_reset": now}},
            )
            user["usage_count"] = 0

        # Check usage limit
        if user.get("usage_count", 0) >= 3:
            time_until_reset = (user.get("last_reset", now) + timedelta(hours=6)) - now
            hours = int(time_until_reset.total_seconds() // 3600)
            minutes = int((time_until_reset.total_seconds() % 3600) // 60)
            return False, f"Usage limit reached. Resets in {hours}h {minutes}m"

        return True, None

    def increment_usage(self, user_id):
        """Increment usage counter for user"""
        from bson import ObjectId

        self.users.update_one({"_id": ObjectId(user_id)}, {"$inc": {"usage_count": 1}})

    def get_user_stats(self, user_id):
        """Get user's usage statistics"""
        from bson import ObjectId

        user = self.users.find_one({"_id": ObjectId(user_id)})

        if not user:
            return None

        # Calculate remaining uses for free plan
        remaining_uses = None
        reset_time = None

        if user["plan"] == "free":
            remaining_uses = max(0, 3 - user.get("usage_count", 0))
            reset_time = user.get("last_reset", datetime.utcnow()) + timedelta(hours=6)

        return {
            "plan": user["plan"],
            "usage_count": user.get("usage_count", 0),
            "remaining_uses": remaining_uses,
            "reset_time": reset_time.isoformat() if reset_time else None,
            "subscription_end": (
                user.get("subscription_end").isoformat()
                if user.get("subscription_end")
                else None
            ),
        }

    # ==================== ADMIN METHODS ====================

    def is_admin(self, user_id):
        """Check if user is admin"""
        from bson import ObjectId

        try:
            user = self.users.find_one({"_id": ObjectId(user_id)})
            return user and user.get("role") == "admin"
        except:
            return False

    def make_admin(self, user_id):
        """Make a user an admin"""
        from bson import ObjectId

        try:
            result = self.users.update_one(
                {"_id": ObjectId(user_id)}, {"$set": {"role": "admin"}}
            )
            return result.modified_count > 0
        except Exception as e:
            print(f"Error making admin: {e}")
            return False

    def get_all_users(self, skip=0, limit=50):
        """Get all users with pagination"""
        users = []
        cursor = self.users.find().skip(skip).limit(limit)

        for user in cursor:
            user["_id"] = str(user["_id"])
            if "password" in user:
                del user["password"]
            if "ip_address" in user:
                del user["ip_address"]  # Don't expose IP addresses
            users.append(user)

        total = self.users.count_documents({})

        return {
            "users": users,
            "total": total,
            "page": skip // limit + 1,
            "pages": (total + limit - 1) // limit,
        }

    def delete_user(self, user_id):
        """Delete a user by ID"""
        from bson import ObjectId

        try:
            # Also delete user's community posts and likes
            self.community_posts.delete_many({"author_id": user_id})
            self.community_likes.delete_many({"user_id": ObjectId(user_id)})
            
            result = self.users.delete_one({"_id": ObjectId(user_id)})
            return result.deleted_count > 0
        except:
            return False

    def update_user(self, user_id, updates):
        """Update user details"""
        from bson import ObjectId

        try:
            # Remove sensitive fields that shouldn't be updated directly
            safe_updates = {
                k: v for k, v in updates.items() 
                if k not in ["_id", "password", "ip_address"]
            }

            if safe_updates:
                result = self.users.update_one(
                    {"_id": ObjectId(user_id)}, {"$set": safe_updates}
                )
                return result.modified_count > 0
            return False
        except:
            return False

    def reset_user_usage(self, user_id):
        """Reset usage counter for a user"""
        from bson import ObjectId

        try:
            result = self.users.update_one(
                {"_id": ObjectId(user_id)},
                {"$set": {"usage_count": 0, "last_reset": datetime.utcnow()}},
            )
            return result.modified_count > 0
        except:
            return False

    def change_user_plan(self, user_id, new_plan):
        """Change user's subscription plan"""
        from bson import ObjectId

        try:
            update_data = {"plan": new_plan, "updated_at": datetime.utcnow()}

            # Reset usage if downgrading to free
            if new_plan == "free":
                update_data["usage_count"] = 0
                update_data["last_reset"] = datetime.utcnow()

            result = self.users.update_one(
                {"_id": ObjectId(user_id)}, {"$set": update_data}
            )
            return result.modified_count > 0
        except:
            return False

    def get_statistics(self):
        """Get system statistics"""
        try:
            total_users = self.users.count_documents({})
            free_users = self.users.count_documents({"plan": "free"})
            monthly_users = self.users.count_documents({"plan": "monthly"})
            yearly_users = self.users.count_documents({"plan": "yearly"})
            admin_users = self.users.count_documents({"role": "admin"})

            # Get usage statistics
            pipeline = [
                {
                    "$group": {
                        "_id": None,
                        "total_usage": {"$sum": "$usage_count"},
                        "avg_usage": {"$avg": "$usage_count"},
                    }
                }
            ]

            usage_stats = list(self.users.aggregate(pipeline))

            # Get community statistics
            total_posts = self.community_posts.count_documents({})
            total_likes = self.community_likes.count_documents({})

            return {
                "total_users": total_users,
                "free_users": free_users,
                "monthly_users": monthly_users,
                "yearly_users": yearly_users,
                "admin_users": admin_users,
                "total_usage": usage_stats[0]["total_usage"] if usage_stats else 0,
                "avg_usage": (
                    round(usage_stats[0]["avg_usage"], 2) if usage_stats else 0
                ),
                "total_posts": total_posts,
                "total_likes": total_likes,
            }
        except Exception as e:
            print(f"Error getting statistics: {e}")
            return {
                "total_users": 0,
                "free_users": 0,
                "monthly_users": 0,
                "yearly_users": 0,
                "admin_users": 0,
                "total_usage": 0,
                "avg_usage": 0,
                "total_posts": 0,
                "total_likes": 0,
            }

    # ==================== COMMUNITY METHODS ====================
    
    def create_community_post(self, post_data):
        """Create a new community post"""
        try:
            post = {
                'title': post_data['title'],
                'description': post_data.get('description', ''),
                'code': post_data['code'],
                'category': post_data['category'],
                'author_id': post_data['author_id'],
                'author': post_data['author'],
                'created_at': datetime.utcnow(),
                'likes_count': 0,
                'downloads_count': 0,
                'featured': False
            }
            
            result = self.community_posts.insert_one(post)
            post['_id'] = str(result.inserted_id)
            
            return post
        except Exception as e:
            print(f"Error creating community post: {e}")
            return None

    def get_community_posts(self, page=1, limit=20, category=None):
        """Get community posts with pagination and filtering"""
        try:
            from bson import ObjectId
            
            skip = (page - 1) * limit
            
            # Build filter
            filter_query = {}
            if category and category != 'All':
                filter_query['category'] = category
            
            # Get posts with likes info for current user if authenticated
            posts = []
            cursor = self.community_posts.find(filter_query).sort('created_at', -1).skip(skip).limit(limit)
            
            for post in cursor:
                post['_id'] = str(post['_id'])
                post['user_liked'] = False  # Will be updated in the API if user is authenticated
                posts.append(post)
            
            total = self.community_posts.count_documents(filter_query)
            
            return {
                'posts': posts,
                'total': total,
                'page': page,
                'pages': (total + limit - 1) // limit
            }
        except Exception as e:
            print(f"Error getting community posts: {e}")
            return {'posts': [], 'total': 0, 'page': 1, 'pages': 0}

    def toggle_post_like(self, post_id, user_id):
        """Like or unlike a post"""
        try:
            from bson import ObjectId
            
            # Check if user already liked this post
            existing_like = self.community_likes.find_one({
                'post_id': ObjectId(post_id),
                'user_id': ObjectId(user_id)
            })
            
            if existing_like:
                # Unlike - remove like and decrement count
                self.community_likes.delete_one({'_id': existing_like['_id']})
                self.community_posts.update_one(
                    {'_id': ObjectId(post_id)},
                    {'$inc': {'likes_count': -1}}
                )
                action = 'unliked'
            else:
                # Like - add like and increment count
                like_data = {
                    'post_id': ObjectId(post_id),
                    'user_id': ObjectId(user_id),
                    'created_at': datetime.utcnow()
                }
                self.community_likes.insert_one(like_data)
                self.community_posts.update_one(
                    {'_id': ObjectId(post_id)},
                    {'$inc': {'likes_count': 1}}
                )
                action = 'liked'
            
            # Get updated post
            post = self.community_posts.find_one({'_id': ObjectId(post_id)})
            
            return {
                'action': action,
                'likes_count': post['likes_count'] if post else 0
            }
        except Exception as e:
            print(f"Error toggling like: {e}")
            return {'action': 'error', 'likes_count': 0}

    def increment_post_downloads(self, post_id):
        """Increment download count for a post"""
        try:
            from bson import ObjectId
            
            result = self.community_posts.update_one(
                {'_id': ObjectId(post_id)},
                {'$inc': {'downloads_count': 1}}
            )
            return result.modified_count > 0
        except Exception as e:
            print(f"Error incrementing downloads: {e}")
            return False

    def check_user_liked_post(self, post_id, user_id):
        """Check if a user liked a specific post"""
        try:
            from bson import ObjectId
            
            like = self.community_likes.find_one({
                'post_id': ObjectId(post_id),
                'user_id': ObjectId(user_id)
            })
            return like is not None
        except Exception as e:
            print(f"Error checking user like: {e}")
            return False

    def get_community_posts_with_user_likes(self, page=1, limit=20, category=None, user_id=None):
        """Get community posts with user like status"""
        try:
            from bson import ObjectId
            
            skip = (page - 1) * limit
            
            # Build filter
            filter_query = {}
            if category and category != 'All':
                filter_query['category'] = category
            
            posts = []
            cursor = self.community_posts.find(filter_query).sort([('featured', -1), ('created_at', -1)]).skip(skip).limit(limit)
            
            for post in cursor:
                post['_id'] = str(post['_id'])
                
                # Check if current user liked this post
                if user_id:
                    post['user_liked'] = self.check_user_liked_post(post['_id'], user_id)
                else:
                    post['user_liked'] = False
                    
                posts.append(post)
            
            total = self.community_posts.count_documents(filter_query)
            
            return {
                'posts': posts,
                'total': total,
                'page': page,
                'pages': (total + limit - 1) // limit
            }
        except Exception as e:
            print(f"Error getting community posts with user likes: {e}")
            return {'posts': [], 'total': 0, 'page': 1, 'pages': 0}

    def delete_community_post(self, post_id, user_id=None, admin_delete=False):
        """Delete a community post (by author or admin)"""
        try:
            from bson import ObjectId
            
            # Build query - admin can delete any, user can only delete their own
            if admin_delete:
                query = {'_id': ObjectId(post_id)}
            else:
                query = {'_id': ObjectId(post_id), 'author_id': user_id}
            
            # Delete the post
            result = self.community_posts.delete_one(query)
            
            if result.deleted_count > 0:
                # Also delete all likes for this post
                self.community_likes.delete_many({'post_id': ObjectId(post_id)})
                return True
            
            return False
        except Exception as e:
            print(f"Error deleting community post: {e}")
            return False

    def feature_community_post(self, post_id, featured=True):
        """Feature or unfeature a community post (admin only)"""
        try:
            from bson import ObjectId
            
            result = self.community_posts.update_one(
                {'_id': ObjectId(post_id)},
                {'$set': {'featured': featured}}
            )
            return result.modified_count > 0
        except Exception as e:
            print(f"Error featuring post: {e}")
            return False

    def get_user_posts(self, user_id, page=1, limit=10):
        """Get posts created by a specific user"""
        try:
            skip = (page - 1) * limit
            
            posts = []
            cursor = self.community_posts.find({'author_id': user_id}).sort('created_at', -1).skip(skip).limit(limit)
            
            for post in cursor:
                post['_id'] = str(post['_id'])
                posts.append(post)
            
            total = self.community_posts.count_documents({'author_id': user_id})
            
            return {
                'posts': posts,
                'total': total,
                'page': page,
                'pages': (total + limit - 1) // limit
            }
        except Exception as e:
            print(f"Error getting user posts: {e}")
            return {'posts': [], 'total': 0, 'page': 1, 'pages': 0}