"""
RATE LIMITER - FIXED (No increment past limit)
"""
import os
import sys
import time
import redis
from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})

REDIS_HOST = os.getenv('REDIS_HOST', 'redis')
REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))

LIMITS = {
    'default': {'count': 20, 'window': 60},
    'borrow': {'count': 5, 'window': 60},
    'return': {'count': 10, 'window': 60},
}

redis_client = None
memory_store = {}


def get_redis():
    global redis_client
    if redis_client is None:
        try:
            redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True, socket_timeout=5)
            redis_client.ping()
            print(f"[RATE] Connected to Redis", file=sys.stdout)
        except Exception as e:
            print(f"[RATE] Redis unavailable, using memory", file=sys.stderr)
            redis_client = None
    return redis_client


def get_key(user_id, operation):
    return f"rate:{user_id}:{operation}"


def check_limit_redis(user_id, operation):
    r = get_redis()
    if not r:
        return check_limit_memory(user_id, operation)
    
    cfg = LIMITS.get(operation, LIMITS['default'])
    max_req = cfg['count']
    window = cfg['window']
    key = get_key(user_id, operation)
    now = time.time()
    
    try:
        r.zremrangebyscore(key, 0, now - window)
        count = r.zcard(key)
        
        if count >= max_req:
            oldest = r.zrange(key, 0, 0, withscores=True)
            retry = int(oldest[0][1] + window - now) + 1 if oldest else window
            print(f"[RATE] BLOCKED {user_id}: {count}/{max_req}", file=sys.stdout)
            return {'allowed': False, 'current_count': count, 'max_requests': max_req, 'retry_after': retry, 'percentage_used': 100}
        
        r.zadd(key, {str(now): now})
        r.expire(key, window + 1)
        count += 1
        print(f"[RATE] OK {user_id}: {count}/{max_req}", file=sys.stdout)
        return {'allowed': True, 'current_count': count, 'max_requests': max_req, 'remaining': max_req - count, 'percentage_used': round(count/max_req*100, 1)}
    except Exception as e:
        print(f"[RATE] Error: {e}", file=sys.stderr)
        return check_limit_memory(user_id, operation)


def check_limit_memory(user_id, operation):
    cfg = LIMITS.get(operation, LIMITS['default'])
    max_req = cfg['count']
    window = cfg['window']
    key = get_key(user_id, operation)
    now = time.time()
    
    if key not in memory_store:
        memory_store[key] = []
    
    memory_store[key] = [t for t in memory_store[key] if t > now - window]
    count = len(memory_store[key])
    
    if count >= max_req:
        retry = int(memory_store[key][0] + window - now) + 1
        return {'allowed': False, 'current_count': count, 'max_requests': max_req, 'retry_after': retry, 'percentage_used': 100}
    
    memory_store[key].append(now)
    count += 1
    return {'allowed': True, 'current_count': count, 'max_requests': max_req, 'remaining': max_req - count, 'percentage_used': round(count/max_req*100, 1)}


@app.route('/', methods=['GET'])
def health():
    r = get_redis()
    return jsonify({"status": "running", "redis": "connected" if r else "memory", "limits": LIMITS}), 200


@app.route('/check', methods=['POST'])
def check():
    data = request.get_json(silent=True) or {}
    user_id = data.get('user_id')
    operation = data.get('operation', 'default')
    
    if not user_id:
        return jsonify({"error": "Missing user_id"}), 400
    
    result = check_limit_redis(user_id, operation)
    
    if result['allowed']:
        return jsonify({"status": "allowed", **result}), 200
    else:
        resp = jsonify({"status": "blocked", "error": "Rate limit exceeded", **result})
        resp.headers['Retry-After'] = str(result.get('retry_after', 60))
        return resp, 429


@app.route('/status/<user_id>', methods=['GET'])
def status(user_id):
    """Get status WITHOUT incrementing"""
    operation = request.args.get('operation', 'borrow')
    cfg = LIMITS.get(operation, LIMITS['default'])
    max_req = cfg['count']
    window = cfg['window']
    
    r = get_redis()
    now = time.time()
    
    if r:
        key = get_key(user_id, operation)
        r.zremrangebyscore(key, 0, now - window)
        count = r.zcard(key)
    else:
        key = get_key(user_id, operation)
        if key in memory_store:
            memory_store[key] = [t for t in memory_store[key] if t > now - window]
            count = len(memory_store[key])
        else:
            count = 0
    
    return jsonify({
        "user_id": user_id,
        "operation": operation,
        "current_count": count,
        "max_requests": max_req,
        "remaining": max(0, max_req - count),
        "percentage_used": min(100, round(count/max_req*100, 1))
    }), 200


@app.route('/reset/<user_id>', methods=['DELETE'])
def reset(user_id):
    """Reset rate limit for user"""
    r = get_redis()
    for op in LIMITS.keys():
        key = get_key(user_id, op)
        if r:
            r.delete(key)
        elif key in memory_store:
            del memory_store[key]
    return jsonify({"message": f"Reset limits for {user_id}"}), 200


@app.route('/limits', methods=['GET'])
def get_limits():
    return jsonify(LIMITS), 200


if __name__ == '__main__':
    print("Starting Rate Limiter...", file=sys.stdout)
    get_redis()
    app.run(host='0.0.0.0', port=5000)