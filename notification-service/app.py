"""
NOTIFICATION SERVICE - FIXED
"""
import os
import sys
from datetime import datetime
from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})

DB_URL = os.getenv('DATABASE_URL', 'postgresql://admin:dbpassword@db-service:5432/library_db')
app.config['SQLALCHEMY_DATABASE_URI'] = DB_URL
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {"pool_pre_ping": True, "pool_recycle": 300}

db = SQLAlchemy(app)

class Notification(db.Model):
    __tablename__ = 'notifications'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(255), nullable=False, index=True)
    message = db.Column(db.Text, nullable=False)
    type = db.Column(db.String(50), default='INFO')
    read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'title': self._get_title(),
            'message': self.message,
            'type': self.type,
            'read': self.read,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'time_ago': self._time_ago()
        }
    
    def _get_title(self):
        titles = {
            'LOAN_CONFIRMED': 'Book Borrowed',
            'RETURN_CONFIRMED': 'Book Returned',
            'INFO': 'Notification'
        }
        return titles.get(self.type, 'Notification')
    
    def _time_ago(self):
        if not self.created_at:
            return 'unknown'
        diff = datetime.utcnow() - self.created_at
        if diff.days > 0:
            return f"{diff.days}d ago"
        elif diff.seconds >= 3600:
            return f"{diff.seconds // 3600}h ago"
        elif diff.seconds >= 60:
            return f"{diff.seconds // 60}m ago"
        return "just now"


@app.route('/', methods=['GET'])
def health():
    try:
        db.session.execute(db.text('SELECT 1'))
        return jsonify({"status": "Notification Service running", "db": "connected"}), 200
    except Exception as e:
        return jsonify({"status": "running", "db": str(e)}), 200


@app.route('/notify', methods=['POST'])
def create_notification():
    try:
        data = request.json
        print(f"[NOTIF] Received: {data}", file=sys.stdout)
        
        if not data or not data.get('user_id') or not data.get('message'):
            return jsonify({"error": "Missing user_id or message"}), 400
        
        notif = Notification(
            user_id=data['user_id'],
            message=data['message'],
            type=data.get('type', 'INFO')
        )
        db.session.add(notif)
        db.session.commit()
        
        print(f"[NOTIF] Created notification {notif.id} for user {data['user_id']}", file=sys.stdout)
        return jsonify({"message": "Notification created", "id": notif.id}), 201
        
    except Exception as e:
        db.session.rollback()
        print(f"[NOTIF] Error: {e}", file=sys.stderr)
        return jsonify({"error": str(e)}), 500


@app.route('/notifications', methods=['GET'])
def get_notifications():
    user_id = request.args.get('user_id')
    if not user_id:
        return jsonify({"error": "Missing user_id"}), 400
    
    try:
        print(f"[NOTIF] Fetching notifications for user: {user_id}", file=sys.stdout)
        
        query = Notification.query.filter_by(user_id=user_id)
        
        if request.args.get('unread_only') == 'true':
            query = query.filter_by(read=False)
        
        notifs = query.order_by(Notification.created_at.desc()).limit(50).all()
        unread_count = Notification.query.filter_by(user_id=user_id, read=False).count()
        
        print(f"[NOTIF] Found {len(notifs)} notifications, {unread_count} unread", file=sys.stdout)
        
        return jsonify({
            "notifications": [n.to_dict() for n in notifs],
            "total": len(notifs),
            "unread_count": unread_count
        }), 200
        
    except Exception as e:
        print(f"[NOTIF] Error: {e}", file=sys.stderr)
        return jsonify({"error": str(e)}), 500


@app.route('/notifications/<int:notif_id>/read', methods=['PUT', 'PATCH'])
def mark_as_read(notif_id):
    try:
        notif = Notification.query.get(notif_id)
        if not notif:
            return jsonify({"error": "Not found"}), 404
        notif.read = True
        db.session.commit()
        return jsonify({"message": "Marked as read"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route('/notifications/read-all', methods=['PUT', 'PATCH'])
def mark_all_read():
    user_id = request.args.get('user_id')
    if not user_id:
        return jsonify({"error": "Missing user_id"}), 400
    
    try:
        updated = Notification.query.filter_by(user_id=user_id, read=False).update({'read': True})
        db.session.commit()
        return jsonify({"message": f"Marked {updated} as read"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route('/notifications/count', methods=['GET'])
def get_count():
    user_id = request.args.get('user_id')
    if not user_id:
        return jsonify({"error": "Missing user_id"}), 400
    
    total = Notification.query.filter_by(user_id=user_id).count()
    unread = Notification.query.filter_by(user_id=user_id, read=False).count()
    return jsonify({"total": total, "unread": unread}), 200


# Debug endpoint
@app.route('/debug/all', methods=['GET'])
def debug_all():
    notifs = Notification.query.order_by(Notification.created_at.desc()).limit(100).all()
    return jsonify([{"id": n.id, "user_id": n.user_id, "message": n.message, "type": n.type} for n in notifs]), 200


def init_db():
    try:
        with app.app_context():
            db.create_all()
            print("[NOTIF] Database tables ready", file=sys.stdout)
    except Exception as e:
        print(f"[NOTIF] DB init error: {e}", file=sys.stderr)


if __name__ == '__main__':
    print("Starting Notification Service...", file=sys.stdout)
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=False)