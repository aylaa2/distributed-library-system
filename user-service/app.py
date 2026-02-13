"""
USER SERVICE
=============
Manages user profiles and roles (admin / librarian / reader)
Syncs metadata from Keycloak tokens for automatic profile creation

Features:
- Automatic profile creation from Keycloak JWT tokens
- Role management with hierarchy (admin > librarian > reader)
- Role-based access control decorators
- User CRUD operations
- Statistics endpoint

Database columns: id, keycloak_id, username, email, role, created_at
"""

import os
import sys
from datetime import datetime
from functools import wraps
from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from jose import jwt

# ============================================
# APP CONFIGURATION
# ============================================

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})

# Database configuration from environment variables
DB_USER = os.getenv('DB_USER', 'admin')
DB_PASSWORD = os.getenv('DB_PASSWORD', 'dbpassword')
DB_HOST = os.getenv('DB_HOST', 'db-service')
DB_PORT = os.getenv('DB_PORT', '5432')
DB_NAME = os.getenv('DB_NAME', 'library_db')

DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URL
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {"pool_pre_ping": True, "pool_recycle": 300}

db = SQLAlchemy(app)


# ============================================
# DATABASE MODEL
# ============================================

class User(db.Model):
    """User profile model - synced from Keycloak"""
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    keycloak_id = db.Column(db.String(255), unique=True, nullable=False, index=True)
    username = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(50), default='reader')  # admin, librarian, reader
    is_active = db.Column(db.Boolean, default=True)  # Account status
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        """Convert user to dictionary for JSON response"""
        return {
            'id': self.id,
            'keycloak_id': self.keycloak_id,
            'username': self.username,
            'email': self.email,
            'role': self.role,
            'is_active': self.is_active if self.is_active is not None else True,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
    
    def has_role(self, required_role):
        """Check if user has required role or higher in hierarchy"""
        hierarchy = {'reader': 0, 'librarian': 1, 'admin': 2}
        return hierarchy.get(self.role, 0) >= hierarchy.get(required_role, 0)


# ============================================
# AUTHENTICATION HELPERS
# ============================================

def extract_token_claims(auth_header):
    """Extract claims from JWT token without verification"""
    if not auth_header:
        return None
    try:
        token = auth_header.replace('Bearer ', '')
        return jwt.get_unverified_claims(token)
    except Exception as e:
        print(f"[AUTH] Token decode error: {e}", file=sys.stderr)
        return None


def get_user_id_from_token(auth_header):
    """Get user's keycloak_id (sub claim) from token"""
    claims = extract_token_claims(auth_header)
    return claims.get('sub') if claims else None


def extract_role_from_token(claims):
    """
    Extract role from Keycloak token.
    Checks both realm_access and resource_access for roles.
    """
    role = 'reader'  # Default role
    
    # Check realm_access roles (global roles)
    realm_roles = claims.get('realm_access', {}).get('roles', [])
    
    # Check resource_access roles (client-specific roles)
    client_roles = []
    for client, access in claims.get('resource_access', {}).items():
        client_roles.extend(access.get('roles', []))
    
    all_roles = realm_roles + client_roles
    
    # Determine highest role from token
    if 'admin' in all_roles or 'library-admin' in all_roles:
        role = 'admin'
    elif 'librarian' in all_roles or 'library-librarian' in all_roles:
        role = 'librarian'
    
    print(f"[AUTH] Token roles: {all_roles} -> {role}", file=sys.stdout)
    return role


# ============================================
# AUTHENTICATION DECORATORS
# ============================================

def require_auth(f):
    """Decorator: Require valid authentication"""
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get('Authorization')
        user_id = get_user_id_from_token(auth_header)
        if not user_id:
            return jsonify({"error": "Authentication required"}), 401
        request.user_id = user_id
        return f(*args, **kwargs)
    return decorated


def require_role(required_role):
    """Decorator: Require specific role or higher"""
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            auth_header = request.headers.get('Authorization')
            user_id = get_user_id_from_token(auth_header)
            if not user_id:
                return jsonify({"error": "Authentication required"}), 401
            
            user = User.query.filter_by(keycloak_id=user_id).first()
            if not user:
                return jsonify({"error": "User not found. Please sync first."}), 404
            
            if not user.has_role(required_role):
                return jsonify({
                    "error": f"Access denied. Required role: {required_role}",
                    "your_role": user.role
                }), 403
            
            request.user_id = user_id
            request.current_user = user
            return f(*args, **kwargs)
        return decorated
    return decorator


# ============================================
# HEALTH CHECK ENDPOINT
# ============================================

@app.route('/', methods=['GET'])
def health():
    """Health check endpoint with database status"""
    try:
        db.session.execute(db.text('SELECT 1'))
        user_count = User.query.count()
        return jsonify({
            "service": "User Service",
            "status": "running",
            "database": "connected",
            "total_users": user_count,
            "roles": ["admin", "librarian", "reader"],
            "endpoints": {
                "POST /sync": "Sync user from Keycloak token",
                "GET /profile": "Get current user profile",
                "GET /users": "List all users",
                "GET /users/:id": "Get user by keycloak_id",
                "PUT /users/:id/role": "Update user role (admin only)",
                "PUT /users/:id/activate": "Activate user account (admin only)",
                "PUT /users/:id/deactivate": "Deactivate user account (admin only)",
                "DELETE /users/:id": "Delete user (admin only)",
                "GET /stats": "Get user statistics",
                "GET /check-role": "Check if user has a role"
            }
        }), 200
    except Exception as e:
        return jsonify({
            "service": "User Service",
            "status": "running",
            "database": f"error: {str(e)}"
        }), 200


# ============================================
# USER SYNC ENDPOINT
# ============================================

@app.route('/sync', methods=['POST'])
def sync_user():
    """
    Sync user profile from Keycloak token.
    Creates new user or updates existing one.
    Called automatically when user logs in via frontend.
    """
    auth_header = request.headers.get('Authorization')
    claims = extract_token_claims(auth_header)
    
    if not claims:
        return jsonify({"error": "Invalid or missing token"}), 401
    
    # Extract user info from Keycloak token
    keycloak_id = claims.get('sub')
    username = claims.get('preferred_username', claims.get('name', 'unknown'))
    email = claims.get('email', '')
    token_role = extract_role_from_token(claims)
    
    try:
        user = User.query.filter_by(keycloak_id=keycloak_id).first()
        
        if user:
            # Update existing user
            user.username = username
            user.email = email
            # Upgrade role if token has higher role
            hierarchy = {'reader': 0, 'librarian': 1, 'admin': 2}
            if hierarchy.get(token_role, 0) > hierarchy.get(user.role, 0):
                user.role = token_role
                print(f"[SYNC] Upgraded {username} to {token_role}", file=sys.stdout)
            print(f"[SYNC] Updated: {username} ({user.role})", file=sys.stdout)
        else:
            # Create new user
            user = User(
                keycloak_id=keycloak_id,
                username=username,
                email=email,
                role=token_role
            )
            db.session.add(user)
            print(f"[SYNC] Created: {username} ({token_role})", file=sys.stdout)
        
        db.session.commit()
        return jsonify({"message": "User synced successfully", "user": user.to_dict()}), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"[SYNC] Error: {e}", file=sys.stderr)
        return jsonify({"error": str(e)}), 500


# ============================================
# PROFILE ENDPOINTS
# ============================================

@app.route('/profile', methods=['GET'])
@require_auth
def get_profile():
    """Get current user's profile"""
    user = User.query.filter_by(keycloak_id=request.user_id).first()
    if not user:
        return jsonify({"error": "User not found. Please sync first."}), 404
    return jsonify(user.to_dict()), 200


# ============================================
# USER MANAGEMENT ENDPOINTS
# ============================================

@app.route('/users', methods=['GET'])
def get_all_users():
    """
    Get all users with optional filtering.
    Query params: role, search
    """
    try:
        role_filter = request.args.get('role')
        search = request.args.get('search')
        
        query = User.query
        
        if role_filter:
            query = query.filter_by(role=role_filter)
        
        if search:
            query = query.filter(
                (User.username.ilike(f'%{search}%')) |
                (User.email.ilike(f'%{search}%'))
            )
        
        users = query.order_by(User.created_at.desc()).all()
        
        # Calculate statistics
        stats = {
            'total': len(users),
            'admins': sum(1 for u in users if u.role == 'admin'),
            'librarians': sum(1 for u in users if u.role == 'librarian'),
            'readers': sum(1 for u in users if u.role == 'reader')
        }
        
        return jsonify({"users": [u.to_dict() for u in users], "stats": stats}), 200
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/users/<user_id>', methods=['GET'])
def get_user(user_id):
    """Get a specific user by keycloak_id"""
    user = User.query.filter_by(keycloak_id=user_id).first()
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify(user.to_dict()), 200


@app.route('/users/<user_id>/role', methods=['PUT'])
@require_role('admin')
def update_role(user_id):
    """Update a user's role (admin only)"""
    data = request.get_json(silent=True)
    if not data or not data.get('role'):
        return jsonify({"error": "Missing role in request body"}), 400
    
    new_role = data['role'].lower()
    if new_role not in ['reader', 'librarian', 'admin']:
        return jsonify({"error": "Invalid role. Must be: reader, librarian, or admin"}), 400
    
    user = User.query.filter_by(keycloak_id=user_id).first()
    if not user:
        return jsonify({"error": "User not found"}), 404
    
    # Prevent admin from demoting themselves
    if user_id == request.user_id and new_role != 'admin':
        return jsonify({"error": "Cannot demote yourself"}), 400
    
    old_role = user.role
    user.role = new_role
    
    try:
        db.session.commit()
        print(f"[ROLE] Changed {user.username}: {old_role} -> {new_role}", file=sys.stdout)
        return jsonify({
            "message": f"Role changed: {old_role} -> {new_role}",
            "user": user.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route('/users/<user_id>', methods=['DELETE'])
@require_role('admin')
def delete_user(user_id):
    """Delete a user (admin only)"""
    # Prevent admin from deleting themselves
    if user_id == request.user_id:
        return jsonify({"error": "Cannot delete yourself"}), 400
    
    user = User.query.filter_by(keycloak_id=user_id).first()
    if not user:
        return jsonify({"error": "User not found"}), 404
    
    try:
        username = user.username
        db.session.delete(user)
        db.session.commit()
        print(f"[DELETE] Deleted user: {username}", file=sys.stdout)
        return jsonify({"message": f"User {username} deleted successfully"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


# ============================================
# ACCOUNT ACTIVATION/DEACTIVATION
# ============================================

@app.route('/users/<user_id>/activate', methods=['PUT'])
@require_role('admin')
def activate_user(user_id):
    """Activate a user account (admin only)"""
    user = User.query.filter_by(keycloak_id=user_id).first()
    if not user:
        return jsonify({"error": "User not found"}), 404
    
    user.is_active = True
    
    try:
        db.session.commit()
        print(f"[ACTIVATE] Activated user: {user.username}", file=sys.stdout)
        return jsonify({
            "message": f"User {user.username} activated",
            "user": user.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route('/users/<user_id>/deactivate', methods=['PUT'])
@require_role('admin')
def deactivate_user(user_id):
    """Deactivate a user account (admin only)"""
    # Prevent admin from deactivating themselves
    if user_id == request.user_id:
        return jsonify({"error": "Cannot deactivate yourself"}), 400
    
    user = User.query.filter_by(keycloak_id=user_id).first()
    if not user:
        return jsonify({"error": "User not found"}), 404
    
    user.is_active = False
    
    try:
        db.session.commit()
        print(f"[DEACTIVATE] Deactivated user: {user.username}", file=sys.stdout)
        return jsonify({
            "message": f"User {user.username} deactivated",
            "user": user.to_dict()
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


# ============================================
# STATISTICS ENDPOINT
# ============================================

@app.route('/stats', methods=['GET'])
def get_stats():
    """Get user statistics"""
    try:
        total = User.query.count()
        active = User.query.filter_by(is_active=True).count()
        inactive = User.query.filter_by(is_active=False).count()
        by_role = {
            'admin': User.query.filter_by(role='admin').count(),
            'librarian': User.query.filter_by(role='librarian').count(),
            'reader': User.query.filter_by(role='reader').count()
        }
        return jsonify({
            "total_users": total,
            "active_users": active,
            "inactive_users": inactive,
            "by_role": by_role
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ============================================
# ROLE CHECK ENDPOINT
# ============================================

@app.route('/check-role', methods=['GET'])
@require_auth
def check_role():
    """Check if current user has a specific role"""
    required = request.args.get('role', 'reader')
    user = User.query.filter_by(keycloak_id=request.user_id).first()
    
    if not user:
        return jsonify({"error": "User not found"}), 404
    
    return jsonify({
        "user_id": user.keycloak_id,
        "user_role": user.role,
        "required_role": required,
        "has_access": user.has_role(required)
    }), 200


# ============================================
# MAIN
# ============================================

if __name__ == '__main__':
    print("=" * 50, file=sys.stdout)
    print("Starting User Service...", file=sys.stdout)
    print(f"Database: {DB_HOST}:{DB_PORT}/{DB_NAME}", file=sys.stdout)
    print("=" * 50, file=sys.stdout)
    app.run(host='0.0.0.0', port=5000, debug=False)