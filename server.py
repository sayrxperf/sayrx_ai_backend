from flask import Flask, request, jsonify
import requests
from flask_cors import CORS, cross_origin
from sdk_parser import SDKParser
from code_generator import ACCodeGenerator
from database import Database
from auth import create_access_token, verify_token
import os
import json
import stripe
import re
from functools import wraps
from dotenv import load_dotenv
from collections import defaultdict
from time import time
from datetime import datetime

load_dotenv()

app = Flask(__name__)
app.config["CORS_HEADERS"] = "Content-Type"
CORS(app, origins="*", allow_headers="*", methods=["GET", "POST", "OPTIONS"])

# Initialize services
parser = SDKParser()
generator = None
db = Database()
stripe.api_key = os.getenv("STRIPE_SECRET_KEY")

# Rate limiting storage (in production, use Redis)
download_rate_limit = defaultdict(lambda: {"count": 0, "reset_time": time()})
registration_rate_limit = defaultdict(lambda: {"count": 0, "reset_time": time()})
post_creation_rate_limit = defaultdict(lambda: {"count": 0, "reset_time": time()})


def check_rate_limit(ip, limit_dict, max_requests=5, window_minutes=5):
    """Check if IP is within rate limit"""
    current_time = time()
    window_seconds = window_minutes * 60

    if current_time - limit_dict[ip]["reset_time"] > window_seconds:
        # Reset window
        limit_dict[ip] = {"count": 1, "reset_time": current_time}
        return True

    if limit_dict[ip]["count"] >= max_requests:
        return False

    limit_dict[ip]["count"] += 1
    return True


def get_client_ip():
    """Get client IP address"""
    return request.environ.get(
        "HTTP_X_FORWARDED_FOR", request.environ.get("REMOTE_ADDR", "unknown")
    )


def require_auth(f):
    """Decorator to require authentication"""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = request.headers.get("Authorization", "").replace("Bearer ", "")

        if not token:
            return jsonify({"error": "No token provided"}), 401

        user_id, error = verify_token(token)

        if error:
            return jsonify({"error": "Invalid token"}), 401

        request.user_id = user_id
        return f(*args, **kwargs)

    return decorated_function


def require_admin(f):
    """Decorator to require admin privileges"""

    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = request.headers.get("Authorization", "").replace("Bearer ", "")

        if not token:
            return jsonify({"error": "No token provided"}), 401

        user_id, error = verify_token(token)

        if error:
            return jsonify({"error": "Invalid token"}), 401

        # Check if user is admin
        if not db.is_admin(user_id):
            return jsonify({"error": "Admin access required"}), 403

        request.user_id = user_id
        return f(*args, **kwargs)

    return decorated_function


# Auth routes
@app.route("/api/auth/register", methods=["POST"])
@cross_origin()
def register():
    """Register a new user with protection against multiple accounts"""
    try:
        # Get client IP
        client_ip = get_client_ip()

        # Check rate limit (max 2 registrations per hour per IP)
        if not check_rate_limit(
            client_ip, registration_rate_limit, max_requests=2, window_minutes=60
        ):
            return (
                jsonify(
                    {"error": "Too many registration attempts. Please try again later."}
                ),
                429,
            )

        data = request.json

        email = data.get("email")
        password = data.get("password")
        name = data.get("name")

        if not email or not password or not name:
            return jsonify({"error": "Missing required fields"}), 400

        # Check email format
        email_pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
        if not re.match(email_pattern, email):
            return jsonify({"error": "Invalid email format"}), 400

        # Check password strength
        if len(password) < 8:
            return (
                jsonify({"error": "Password must be at least 8 characters long"}),
                400,
            )

        user, error = db.create_user(email, password, name, client_ip)

        if error:
            return jsonify({"error": error}), 400

        token = create_access_token({"user_id": str(user["_id"])})

        return jsonify({"token": token, "user": user}), 201

    except Exception as e:
        return jsonify({"error": "Registration failed"}), 500


@app.route("/api/auth/login", methods=["POST"])
@cross_origin()
def login():
    """Login user"""
    data = request.json

    email = data.get("email")
    password = data.get("password")

    if not email or not password:
        return jsonify({"error": "Missing email or password"}), 400

    user, error = db.authenticate_user(email, password)

    if error:
        return jsonify({"error": error}), 401

    token = create_access_token({"user_id": str(user["_id"])})

    return jsonify({"token": token, "user": user}), 200


@app.route("/api/auth/me", methods=["GET"])
@cross_origin()
@require_auth
def get_current_user():
    """Get current user info"""
    user = db.get_user(request.user_id)
    stats = db.get_user_stats(request.user_id)

    if not user:
        return jsonify({"error": "User not found"}), 404

    return jsonify({"user": user, "stats": stats}), 200


# Subscription routes
@app.route("/api/subscription/create-checkout", methods=["POST"])
@cross_origin()
@require_auth
def create_checkout_session():
    """Create Stripe checkout session"""
    data = request.json
    plan = data.get("plan")

    if plan not in ["monthly", "yearly"]:
        return jsonify({"error": "Invalid plan"}), 400

    price_id = {
        "monthly": "price_monthly_id",  # Replace with your Stripe price IDs
        "yearly": "price_yearly_id",
    }[plan]

    try:
        session = stripe.checkout.Session.create(
            payment_method_types=["card"],
            line_items=[
                {
                    "price": price_id,
                    "quantity": 1,
                }
            ],
            mode="subscription",
            success_url=request.host_url + "dashboard?session_id={CHECKOUT_SESSION_ID}",
            cancel_url=request.host_url + "plans",
            metadata={"user_id": request.user_id, "plan": plan},
        )

        return jsonify({"checkout_url": session.url}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# Code generation with usage limits
@app.route("/generate", methods=["POST", "OPTIONS"])
@cross_origin()
@require_auth
def generate():
    """Generate code based on prompt"""
    if request.method == "OPTIONS":
        return jsonify({}), 200

    global generator

    # Check usage limit
    can_use, error_msg = db.check_usage_limit(request.user_id)

    if not can_use:
        return jsonify({"error": error_msg, "limit_reached": True}), 429

    if not generator:
        try:
            kb_path = os.path.join(os.path.dirname(__file__), "knowledge_base.json")
            if os.path.exists(kb_path) and os.path.getsize(kb_path) > 0:
                generator = ACCodeGenerator()
            else:
                parser.parse_sdk()
                generator = ACCodeGenerator()
        except Exception as e:
            generator = ACCodeGenerator()

    try:
        data = request.json
        prompt = data.get("prompt", "")

        generated_code = generator.generate_code(prompt)

        # Increment usage for free plan users
        user = db.get_user(request.user_id)
        if user and user["plan"] == "free":
            db.increment_usage(request.user_id)

        intent = generator.understand_request(prompt)

        return jsonify({"code": generated_code, "intent": intent}), 200

    except Exception as e:
        return jsonify({"error": str(e), "code": "-- Error generating code"}), 200


@app.route("/api/script-categories", methods=["GET"])
@cross_origin()
def get_script_categories():
    """Get all available script categories"""
    global generator

    if not generator:
        generator = ACCodeGenerator()

    categories = generator.get_all_categories()
    return jsonify({"categories": categories}), 200


@app.route("/api/script-options/<category_id>", methods=["GET"])
@cross_origin()
def get_script_options(category_id):
    """Get options for a specific category"""
    global generator

    if not generator:
        generator = ACCodeGenerator()

    options = generator.get_category_options(category_id)
    return jsonify({"options": options}), 200


@app.route("/api/generate-option", methods=["POST"])
@cross_origin()
@require_auth
def generate_from_option():
    """Generate code from a selected option"""
    global generator

    # Check usage limit
    can_use, error_msg = db.check_usage_limit(request.user_id)

    if not can_use:
        return jsonify({"error": error_msg, "limit_reached": True}), 429

    if not generator:
        generator = ACCodeGenerator()

    try:
        data = request.json
        category_id = data.get("category_id")
        option_id = data.get("option_id")

        if not category_id or not option_id:
            return jsonify({"error": "Missing category or option ID"}), 400

        generated_code = generator.generate_from_option(category_id, option_id)

        # Increment usage for free plan users
        user = db.get_user(request.user_id)
        if user and user["plan"] == "free":
            db.increment_usage(request.user_id)

        # Get option details for response
        options = generator.get_category_options(category_id)
        option_details = next((opt for opt in options if opt["id"] == option_id), None)

        return (
            jsonify(
                {
                    "code": generated_code,
                    "option": option_details,
                    "category": category_id,
                }
            ),
            200,
        )

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/combinable-elements/<category_id>", methods=["GET"])
@cross_origin()
def get_combinable_elements(category_id):
    """Get elements that can be combined for a category"""
    global generator

    if not generator:
        generator = ACCodeGenerator()

    elements = generator.get_combinable_elements_for_category(category_id)
    return jsonify({"elements": elements}), 200


@app.route("/api/generate-combination", methods=["POST"])
@cross_origin()
@require_auth
def generate_combination():
    """Generate combined code from selected elements"""
    global generator

    # Check usage limit
    can_use, error_msg = db.check_usage_limit(request.user_id)

    if not can_use:
        return jsonify({"error": error_msg, "limit_reached": True}), 429

    if not generator:
        generator = ACCodeGenerator()

    try:
        data = request.json
        category_id = data.get("category_id")
        selected_elements = data.get("selected_elements", [])

        if not category_id or not selected_elements:
            return jsonify({"error": "Missing category or elements"}), 400

        generated_code = generator.generate_combination(category_id, selected_elements)

        # Increment usage for free plan users
        user = db.get_user(request.user_id)
        if user and user["plan"] == "free":
            db.increment_usage(request.user_id)

        return (
            jsonify(
                {
                    "code": generated_code,
                    "category": category_id,
                    "elements": selected_elements,
                }
            ),
            200,
        )

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# Community routes
@app.route("/api/community/posts", methods=["GET"])
@cross_origin()
def get_community_posts():
    """Get all community posts"""
    try:
        page = request.args.get("page", 1, type=int)
        limit = request.args.get("limit", 20, type=int)
        category = request.args.get("category", None)

        # Check if user is authenticated to show like status
        token = request.headers.get("Authorization", "").replace("Bearer ", "")
        user_id = None

        if token:
            user_id, _ = verify_token(token)

        posts = db.get_community_posts_with_user_likes(page, limit, category, user_id)
        return jsonify(posts), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/community/posts", methods=["POST"])
@cross_origin()
@require_auth
def create_community_post():
    """Create a new community post with rate limiting"""
    try:
        # Check rate limit (max 3 posts per hour per user)
        post_key = f"post_{request.user_id}"
        if not check_rate_limit(
            post_key, post_creation_rate_limit, max_requests=3, window_minutes=60
        ):
            return (
                jsonify(
                    {
                        "error": "Too many posts created. Please wait before creating another."
                    }
                ),
                429,
            )

        data = request.json

        title = data.get("title")
        description = data.get("description")
        code = data.get("code")
        category = data.get("category")
        author = data.get("author")  # Now required

        if not title or not code or not category or not author:
            return (
                jsonify({"error": "Title, author, code, and category are required"}),
                400,
            )

        # Validate title and description length
        if len(title) > 100:
            return jsonify({"error": "Title must be less than 100 characters"}), 400

        if description and len(description) > 500:
            return (
                jsonify({"error": "Description must be less than 500 characters"}),
                400,
            )

        # Validate code length
        if len(code) > 10000:
            return jsonify({"error": "Code must be less than 10,000 characters"}), 400

        user = db.get_user(request.user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        post_data = {
            "title": title.strip(),
            "description": description.strip() if description else "",
            "code": code.strip(),
            "category": category,
            "author_id": request.user_id,
            "author": author.strip(),
        }

        post = db.create_community_post(post_data)
        if not post:
            return jsonify({"error": "Failed to create post"}), 500

        return jsonify({"message": "Post created successfully", "post": post}), 201

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/community/posts/<post_id>/like", methods=["POST"])
@cross_origin()
@require_auth
def toggle_post_like(post_id):
    """Like or unlike a post"""
    try:
        result = db.toggle_post_like(post_id, request.user_id)
        return jsonify(result), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/community/posts/<post_id>/download", methods=["POST"])
@cross_origin()
@require_auth
def increment_download(post_id):
    """Increment download count for a post with rate limiting"""
    try:
        # Get client IP
        client_ip = get_client_ip()

        # Check rate limit (max 3 downloads per minute per IP)
        if not check_rate_limit(
            client_ip, download_rate_limit, max_requests=3, window_minutes=1
        ):
            return (
                jsonify(
                    {"error": "Too many downloads. Please wait before trying again."}
                ),
                429,
            )

        success = db.increment_post_downloads(post_id)
        if success:
            return jsonify({"message": "Download counted"}), 200
        else:
            return jsonify({"error": "Post not found"}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# Keep existing SDK routes
@app.route("/sdk-status", methods=["GET", "OPTIONS"])
@cross_origin()
def sdk_status():
    """Get current SDK parsing status"""
    if request.method == "OPTIONS":
        return jsonify({}), 200

    kb_path = os.path.join(os.path.dirname(__file__), "knowledge_base.json")

    try:
        if os.path.exists(kb_path) and os.path.getsize(kb_path) > 0:
            with open(kb_path, "r", encoding="utf-8") as f:
                kb = json.load(f)

            return (
                jsonify(
                    {
                        "parsed": True,
                        "modules": list(kb.get("modules", {}).keys()),
                        "total_functions": len(kb.get("functions", {})),
                        "total_examples": len(kb.get("examples", [])),
                    }
                ),
                200,
            )
        else:
            return jsonify({"parsed": False}), 200
    except Exception as e:
        return jsonify({"parsed": False}), 200


@app.route("/parse-sdk", methods=["POST", "OPTIONS"])
@cross_origin()
@require_auth
def parse_sdk():
    """Parse the SDK folder"""
    if request.method == "OPTIONS":
        return jsonify({}), 200

    global generator

    try:
        kb_path = os.path.join(os.path.dirname(__file__), "knowledge_base.json")
        if os.path.exists(kb_path):
            os.remove(kb_path)

        knowledge_base = parser.parse_sdk()
        generator = ACCodeGenerator()

        return (
            jsonify(
                {
                    "status": "success",
                    "modules": list(knowledge_base["modules"].keys()),
                    "functions_count": len(knowledge_base["functions"]),
                    "examples_count": len(knowledge_base["examples"]),
                }
            ),
            200,
        )

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# Admin routes
@app.route("/api/admin/verify", methods=["GET"])
@cross_origin()
@require_admin
def verify_admin():
    """Verify admin access"""
    return jsonify({"admin": True}), 200


@app.route("/api/admin/users", methods=["GET"])
@cross_origin()
@require_admin
def get_all_users():
    """Get all users (admin only)"""
    page = request.args.get("page", 1, type=int)
    limit = request.args.get("limit", 50, type=int)
    skip = (page - 1) * limit

    data = db.get_all_users(skip, limit)
    return jsonify(data), 200


@app.route("/api/admin/users/<user_id>", methods=["DELETE"])
@cross_origin()
@require_admin
def delete_user(user_id):
    """Delete a user (admin only)"""
    if user_id == request.user_id:
        return jsonify({"error": "Cannot delete your own account"}), 400

    success = db.delete_user(user_id)

    if success:
        return jsonify({"message": "User deleted successfully"}), 200
    else:
        return jsonify({"error": "User not found"}), 404


@app.route("/api/admin/users/<user_id>", methods=["PUT"])
@cross_origin()
@require_admin
def update_user(user_id):
    """Update user details (admin only)"""
    updates = request.json

    success = db.update_user(user_id, updates)

    if success:
        return jsonify({"message": "User updated successfully"}), 200
    else:
        return jsonify({"error": "Failed to update user"}), 400


@app.route("/api/admin/users/<user_id>/reset-usage", methods=["POST"])
@cross_origin()
@require_admin
def reset_usage(user_id):
    """Reset user usage (admin only)"""
    success = db.reset_user_usage(user_id)

    if success:
        return jsonify({"message": "Usage reset successfully"}), 200
    else:
        return jsonify({"error": "Failed to reset usage"}), 400


@app.route("/api/admin/users/<user_id>/change-plan", methods=["POST"])
@cross_origin()
@require_admin
def change_plan(user_id):
    """Change user plan (admin only)"""
    data = request.json
    new_plan = data.get("plan")

    if new_plan not in ["free", "monthly", "yearly"]:
        return jsonify({"error": "Invalid plan"}), 400

    success = db.change_user_plan(user_id, new_plan)

    if success:
        return jsonify({"message": "Plan changed successfully"}), 200
    else:
        return jsonify({"error": "Failed to change plan"}), 400


@app.route("/api/admin/users/create", methods=["POST"])
@cross_origin()
@require_admin
def admin_create_user():
    """Create a new user (admin only)"""
    data = request.json

    email = data.get("email")
    password = data.get("password")
    name = data.get("name")
    plan = data.get("plan", "free")

    if not email or not password or not name:
        return jsonify({"error": "Missing required fields"}), 400

    user, error = db.create_user(email, password, name)

    if error:
        return jsonify({"error": error}), 400

    # Set plan if not free
    if plan != "free":
        db.change_user_plan(user["_id"], plan)

    return jsonify({"message": "User created successfully", "user": user}), 201


@app.route("/api/admin/statistics", methods=["GET"])
@cross_origin()
@require_admin
def get_statistics():
    """Get system statistics (admin only)"""
    stats = db.get_statistics()
    return jsonify(stats), 200


@app.route("/api/admin/make-admin", methods=["POST"])
@cross_origin()
@require_admin
def make_admin_endpoint():
    """Make a user an admin (admin only)"""
    data = request.json
    email = data.get("email")

    if not email:
        return jsonify({"error": "Email required"}), 400

    user = db.get_user_by_email(email)

    if not user:
        return jsonify({"error": "User not found"}), 404

    success = db.make_admin(user["_id"])

    if success:
        return jsonify({"message": f"{email} is now an admin"}), 200
    else:
        return jsonify({"error": "Failed to grant admin access"}), 400


# Community admin routes
@app.route("/api/admin/community/posts/<post_id>/feature", methods=["POST"])
@cross_origin()
@require_admin
def feature_post(post_id):
    """Feature or unfeature a community post (admin only)"""
    try:
        data = request.json
        featured = data.get("featured", True)

        success = db.feature_community_post(post_id, featured)

        if success:
            action = "featured" if featured else "unfeatured"
            return jsonify({"message": f"Post {action} successfully"}), 200
        else:
            return jsonify({"error": "Post not found"}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/admin/community/posts/<post_id>", methods=["DELETE"])
@cross_origin()
@require_admin
def admin_delete_post(post_id):
    """Delete a community post (admin only)"""
    try:
        success = db.delete_community_post(post_id, admin_delete=True)

        if success:
            return jsonify({"message": "Post deleted successfully"}), 200
        else:
            return jsonify({"error": "Post not found"}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# Add this special route to make yourself admin (use once, then delete)
@app.route("/api/admin/init-admin", methods=["POST"])
@cross_origin()
def init_admin():
    """Initialize first admin - USE ONCE THEN DELETE THIS ENDPOINT"""
    data = request.json
    secret = data.get("secret")
    email = data.get("email")

    # Use a secret key to protect this endpoint
    if secret != "YOUR_SECRET_INIT_KEY_CHANGE_THIS":
        return jsonify({"error": "Invalid secret"}), 403

    user = db.get_user_by_email(email)

    if not user:
        return jsonify({"error": "User not found"}), 404

    success = db.make_admin(user["_id"])

    if success:
        return jsonify({"message": "Admin initialized"}), 200
    else:
        return jsonify({"error": "Failed to initialize admin"}), 400


# Add this endpoint after your other routes
@app.route("/api/report-bug", methods=["POST"])
@cross_origin()
def report_bug():
    """Submit bug report to Discord webhook"""
    try:
        data = request.json

        name = data.get("name")
        email = data.get("email")
        script = data.get("script")
        message = data.get("message")
        generated_code = data.get("generatedCode", "No code provided")

        # Your Discord webhook URL
        DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/1260983841305395211/Ee_fKH7C8yetaN9gyi4-PWPJ9So6NRPNOZOQ_5dhEoXnTIvNUUkuD9S65tQH35a9t_yw"  # Replace with your webhook

        # Create Discord embed
        embed = {
            "embeds": [
                {
                    "title": "🐛 New Bug Report",
                    "color": 15158332,  # Red color
                    "fields": [
                        {"name": "👤 Reporter", "value": name, "inline": True},
                        {"name": "📧 Email", "value": email, "inline": True},
                        {"name": "📜 Broken Script", "value": script, "inline": False},
                        {
                            "name": "📝 Description",
                            "value": message[:1024],  # Discord limit
                            "inline": False,
                        },
                        {
                            "name": "💻 Generated Code",
                            "value": (
                                f"```lua\n{generated_code[:500]}...```"
                                if len(generated_code) > 500
                                else f"```lua\n{generated_code}```"
                            ),
                            "inline": False,
                        },
                    ],
                    "timestamp": datetime.utcnow().isoformat(),
                    "footer": {"text": "Sayrx Lua AI Coder Bug Report"},
                }
            ]
        }

        # Send to Discord
        response = requests.post(DISCORD_WEBHOOK_URL, json=embed)

        if response.status_code == 204:
            return jsonify({"message": "Bug report submitted successfully"}), 200
        else:
            return jsonify({"error": "Failed to submit bug report"}), 500

    except Exception as e:
        print(f"Error submitting bug report: {e}")
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    print("=" * 50)
    print("AC Lua Generator Server Starting...")
    print("=" * 50)
    app.run(debug=False, port=5000, host="0.0.0.0")  # Changed for production
