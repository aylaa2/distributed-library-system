"""
BOOK SERVICE - ORDER OF CHECKS FIXED
=====================================
1. Auth check
2. Book exists check
3. Already borrowed check  <-- BEFORE rate limit!
4. Rate limit check
5. Borrow
"""

import os
import sys
import requests
from datetime import datetime
from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from jose import jwt

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})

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

RATE_LIMITER_URL = os.getenv('RATE_LIMITER_URL', 'http://rate-limiter-service:5000')
NOTIFICATION_URL = os.getenv('NOTIFICATION_URL', 'http://notification-service:5000')


class Book(db.Model):
    __tablename__ = 'books'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    author = db.Column(db.String(255), nullable=False)
    isbn = db.Column(db.String(20), nullable=True)
    available_copies = db.Column(db.Integer, default=1)
    total_copies = db.Column(db.Integer, default=1)

    def to_dict(self):
        return {
            'id': self.id, 'title': self.title, 'author': self.author,
            'isbn': self.isbn, 'available_copies': self.available_copies,
            'total_copies': self.total_copies
        }


class Loan(db.Model):
    __tablename__ = 'loans'
    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey('books.id'), nullable=False)
    user_id = db.Column(db.String(100), nullable=False)
    borrow_date = db.Column(db.DateTime, default=datetime.utcnow)
    return_date = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), default='ACTIVE')
    book = db.relationship('Book', backref='loans')

    def to_dict(self):
        return {
            'id': self.id, 'book_id': self.book_id,
            'book': self.book.to_dict() if self.book else None,
            'user_id': self.user_id,
            'borrow_date': self.borrow_date.isoformat() if self.borrow_date else None,
            'return_date': self.return_date.isoformat() if self.return_date else None,
            'status': self.status
        }


def get_user_from_token(auth_header):
    if not auth_header:
        return None
    try:
        token = auth_header.replace('Bearer ', '')
        payload = jwt.get_unverified_claims(token)
        return payload.get('sub')
    except Exception as e:
        print(f"[AUTH] Error: {e}", file=sys.stderr)
        return None


def check_rate_limit(user_id, operation='borrow'):
    """Check rate limit - only call this right before actual borrow"""
    try:
        resp = requests.post(f"{RATE_LIMITER_URL}/check",
            json={"user_id": user_id, "operation": operation}, timeout=3)
        data = resp.json()
        print(f"[RATE] User {user_id}: {resp.status_code} - {data}", file=sys.stdout)
        if resp.status_code == 429:
            return False, data
        return True, data
    except Exception as e:
        print(f"[RATE] Error: {e}", file=sys.stderr)
        return True, {"error": str(e)}


def send_notification(user_id, message, notif_type="INFO"):
    try:
        resp = requests.post(f"{NOTIFICATION_URL}/notify",
            json={"user_id": user_id, "message": message, "type": notif_type}, timeout=3)
        print(f"[NOTIF] Sent to {user_id}: {resp.status_code}", file=sys.stdout)
    except Exception as e:
        print(f"[NOTIF] Error: {e}", file=sys.stderr)


@app.route('/', methods=['GET'])
def health():
    try:
        db.session.execute(db.text('SELECT 1'))
        return jsonify({"status": "running", "db": "connected"}), 200
    except Exception as e:
        return jsonify({"status": "running", "db": str(e)}), 200


@app.route('/books', methods=['GET'])
def get_books():
    try:
        search = request.args.get('search')
        if search:
            books = Book.query.filter(
                (Book.title.ilike(f'%{search}%')) | (Book.author.ilike(f'%{search}%'))
            ).all()
        else:
            books = Book.query.all()
        return jsonify([b.to_dict() for b in books]), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/books/<int:book_id>', methods=['GET'])
def get_book(book_id):
    book = Book.query.get(book_id)
    if not book:
        return jsonify({"error": "Book not found"}), 404
    return jsonify(book.to_dict()), 200


@app.route('/books', methods=['POST'])
def create_book():
    data = request.get_json(silent=True)
    if not data or not data.get('title') or not data.get('author'):
        return jsonify({"error": "Missing title or author"}), 400
    try:
        book = Book(title=data['title'], author=data['author'], isbn=data.get('isbn'),
            total_copies=data.get('total_copies', 1), available_copies=data.get('total_copies', 1))
        db.session.add(book)
        db.session.commit()
        return jsonify(book.to_dict()), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 400

@app.route('/borrow', methods=['POST'])
def borrow_book():
    # 1. AUTH CHECK
    auth_header = request.headers.get('Authorization')
    user_id = get_user_from_token(auth_header)
    if not user_id:
        return jsonify({"error": "Authentication required"}), 401
    
    # 2. GET BOOK ID
    data = request.get_json(silent=True)
    if not data or not data.get('book_id'):
        return jsonify({"error": "Missing book_id"}), 400
    book_id = data['book_id']
    
    # 3. CHECK BOOK EXISTS (Read-only check)
    # We do a quick check here just to fail fast, but we don't lock yet.
    book = Book.query.get(book_id)
    if not book:
        return jsonify({"error": "Book not found"}), 404
    
    # 4. CHECK COPIES AVAILABLE (Preliminary)
    if book.available_copies <= 0:
        return jsonify({"error": "No copies available"}), 400
    
    # 5. CHECK IF ALREADY BORROWED (BEFORE rate limit!)
    existing = Loan.query.filter_by(user_id=user_id, book_id=book_id, status='ACTIVE').first()
    if existing:
        return jsonify({"error": "You already have this book. Return it first before borrowing again."}), 400
    
    # 6. NOW CHECK RATE LIMIT
    # We do this BEFORE locking the database to keep the system fast.
    allowed, rate_data = check_rate_limit(user_id, 'borrow')
    if not allowed:
        return jsonify({
            "error": "Rate limit exceeded! Please wait before borrowing again.",
            "rate_limit": rate_data,
            "retry_after": rate_data.get('retry_after', 60)
        }), 429
    
    # 7. PERFORM BORROW (CRITICAL SECTION)
    try:
       
        book_locked = Book.query.filter_by(id=book_id).with_for_update().first()
        
        # We must check stock AGAIN inside the lock, just in case it changed while we were checking rate limits.
        if book_locked.available_copies <= 0:
             db.session.rollback()
             return jsonify({"error": "No copies available (snatched by another user)"}), 400

        # Now it is safe to subtract
        loan = Loan(book_id=book_id, user_id=user_id, borrow_date=datetime.utcnow(), status='ACTIVE')
        book_locked.available_copies -= 1
        db.session.add(loan)
        
        db.session.commit()
        
        print(f"[BORROW] User {user_id} borrowed book {book_id}", file=sys.stdout)
        
        # Notifications happen AFTER commit so we don't slow down the DB transaction
        send_notification(user_id, f"You borrowed '{book_locked.title}' by {book_locked.author}", "LOAN_CONFIRMED")
        
        return jsonify({"message": f"Successfully borrowed '{book_locked.title}'", "loan": loan.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        print(f"[BORROW] Error: {e}", file=sys.stderr)
        return jsonify({"error": str(e)}), 500


@app.route('/return', methods=['POST'])
def return_book():
    auth_header = request.headers.get('Authorization')
    user_id = get_user_from_token(auth_header)
    if not user_id:
        return jsonify({"error": "Authentication required"}), 401
    
    data = request.get_json(silent=True)
    if not data or not data.get('book_id'):
        return jsonify({"error": "Missing book_id"}), 400
    book_id = data['book_id']
    
    try:
        loan = Loan.query.filter_by(user_id=user_id, book_id=book_id, status='ACTIVE').first()
        if not loan:
            return jsonify({"error": "No active loan found for this book"}), 404
        
        book = Book.query.get(book_id)
        loan.status = 'RETURNED'
        loan.return_date = datetime.utcnow()
        book.available_copies += 1
        db.session.commit()
        
        print(f"[RETURN] User {user_id} returned book {book_id}", file=sys.stdout)
        send_notification(user_id, f"You returned '{book.title}'. Thank you!", "RETURN_CONFIRMED")
        
        return jsonify({"message": f"Successfully returned '{book.title}'", "loan": loan.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


@app.route('/loans', methods=['GET'])
def get_user_loans():
    auth_header = request.headers.get('Authorization')
    user_id = get_user_from_token(auth_header)
    if not user_id:
        return jsonify({"error": "Authentication required"}), 401
    
    status_filter = request.args.get('status')
    query = Loan.query.filter_by(user_id=user_id)
    if status_filter:
        query = query.filter_by(status=status_filter)
    loans = query.order_by(Loan.borrow_date.desc()).all()
    
    return jsonify({
        "loans": [l.to_dict() for l in loans],
        "active_count": Loan.query.filter_by(user_id=user_id, status='ACTIVE').count()
    }), 200


@app.route('/debug/loans', methods=['GET'])
def debug_loans():
    loans = Loan.query.all()
    return jsonify([{"id": l.id, "book_id": l.book_id, "user_id": l.user_id, "status": l.status} for l in loans]), 200


@app.route('/debug/reset-loans/<user_id>', methods=['DELETE'])
def reset_user_loans(user_id):
    try:
        loans = Loan.query.filter_by(user_id=user_id).all()
        for loan in loans:
            book = Book.query.get(loan.book_id)
            if loan.status == 'ACTIVE' and book:
                book.available_copies += 1
            db.session.delete(loan)
        db.session.commit()
        return jsonify({"message": f"Reset {len(loans)} loans"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": str(e)}), 500


if __name__ == '__main__':
    print("Starting Book Service...", file=sys.stdout)
    app.run(host='0.0.0.0', port=5000, debug=False)