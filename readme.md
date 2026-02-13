#  Distributed Library Management System

A microservices-based library management platform built with Flask, PostgreSQL, Redis, and Docker Swarm.

##  Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│                              FRONTEND                                    │
│                         (http://localhost:3000)                          │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    │               │               │
                    ▼               ▼               ▼
            ┌──────────────┐ ┌──────────────┐ ┌──────────────┐
            │ Book Service │ │ User Service │ │  Keycloak    │
            │   :5000      │ │    :5002     │ │    :8080     │
            └──────────────┘ └──────────────┘ └──────────────┘
                    │               │
                    │               │
        ┌───────────┴───────────────┴───────────┐
        │                                       │
        ▼                                       ▼
┌──────────────────┐                 ┌──────────────────┐
│  Rate Limiter    │                 │  Notification    │
│    Service       │                 │    Service       │
│    :5003         │                 │    :5001         │
│  (ADVANCED #1)   │                 │  (ADVANCED #2)   │
└──────────────────┘                 └──────────────────┘
        │                                       │
        ▼                                       │
┌──────────────────┐                           │
│      Redis       │                           │
│    (Shared       │                           │
│     State)       │                           │
└──────────────────┘                           │
                                               ▼
                                    ┌──────────────────┐
                                    │   PostgreSQL     │
                                    │    Database      │
                                    └──────────────────┘
```

##  Features

### Core Features
-  Book catalog with search and filtering
-  Borrow and return books
-  Reservation system for unavailable books
-  User management with roles (reader, librarian, admin)
-  SSO authentication via Keycloak

### Advanced Features (Required for Project)

#### 1.  Distributed Rate Limiting Service
- **Purpose**: Protects the system from abuse and DoS attacks
- **Technology**: Redis-backed sliding window algorithm
- **Features**:
  - Works across Docker Swarm replicas (truly distributed)
  - Different limits for different operations (borrow: 5/min, search: 30/min)
  - Visual feedback in frontend (progress bar)
  - Returns `429 Too Many Requests` with `Retry-After` header

#### 2.  Notification Service
- **Purpose**: Keeps users informed about their library activity
- **Triggers**:
  - Book borrowed → Notification
  - Book returned → Notification
  - Reservation available → Notification
  - Reservation expired → Notification
- **Features**:
  - PostgreSQL persistence
  - Mark as read (single/all)
  - Unread count badge
  - Replicated for high availability

##  Quick Start

### Prerequisites
- Docker & Docker Compose
- Docker Desktop (for Swarm mode)

### Deployment

```bash
# Clone or navigate to project directory
cd library-system

# Make deploy script executable
chmod +x deploy.sh

# Run deployment
./deploy.sh
```

Choose:
1. **Docker Compose** - For local development
2. **Docker Swarm** - For production-like deployment

### Access URLs
| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Keycloak Admin | http://localhost:8080/auth/admin |
| Book Service API | http://localhost:5000 |
| Notification Service API | http://localhost:5001 |
| User Service API | http://localhost:5002 |
| Rate Limiter API | http://localhost:5003 |

##  Keycloak Configuration

After deployment, you must configure Keycloak:

1. Go to http://localhost:8080/auth/admin
2. Login with `admin` / `admin`
3. Create a new Realm: `library-realm`
4. Create a Client: `library-client`
   - Client authentication: **ON**
   - Valid redirect URIs: `http://localhost:3000/*`
   - Web origins: `http://localhost:3000`
5. Go to **Credentials** tab and copy the Client Secret
6. Update `CLIENT_SECRET` in `frontend/app.js`
7. Rebuild frontend: `docker-compose build frontend`
8. Create a test user in Users section

##  Project Structure

```
library-system/
├── book-service/
│   ├── app.py              # Main API (CRUD, borrow, return, reserve)
│   ├── requirements.txt
│   └── Dockerfile
├── user-service/
│   ├── app.py              # User management & sync
│   ├── requirements.txt
│   └── Dockerfile
├── notification-service/    # ADVANCED FEATURE #2
│   ├── app.py              # Notification CRUD
│   ├── requirements.txt
│   └── Dockerfile
├── rate-limiter-service/   # ADVANCED FEATURE #1
│   ├── app.py              # Redis-based rate limiting
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── index.html
│   ├── styles.css
│   ├── app.js
│   └── Dockerfile
├── docker-compose.yml      # Local development
├── docker-stack.yml        # Swarm deployment
├── deploy.sh               # Deployment script
└── README.md
```

##  Testing the Advanced Features

### Testing Rate Limiter

```bash
# Check rate limiter status
curl http://localhost:5003/

# Check user's current rate limit status
curl http://localhost:5003/status/test-user?operation=borrow

# Test rate limiting (run multiple times)
for i in {1..10}; do
  curl -X POST http://localhost:5003/check \
    -H "Content-Type: application/json" \
    -d '{"user_id": "test-user", "operation": "borrow"}'
  echo ""
done
```

### Testing Notification Service

```bash
# Check notification service status
curl http://localhost:5001/

# Create a test notification
curl -X POST http://localhost:5001/notify \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": "test-user",
    "message": "Test notification",
    "type": "INFO"
  }'

# Get notifications for a user
curl "http://localhost:5001/notifications?user_id=test-user"

# Get unread count
curl "http://localhost:5001/notifications/count?user_id=test-user"

# Mark notification as read
curl -X PUT http://localhost:5001/notifications/1/read
```

## 🔧 API Reference

### Book Service (Port 5000)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/books` | List all books |
| GET | `/books?search=term` | Search books |
| GET | `/books/:id` | Get single book |
| POST | `/books` | Create book (admin) |
| PUT | `/books/:id` | Update book |
| DELETE | `/books/:id` | Delete book |
| POST | `/borrow` | Borrow a book |
| POST | `/return` | Return a book |
| GET | `/loans` | Get user's loans |
| POST | `/reserve` | Reserve a book |
| GET | `/reservations` | Get user's reservations |

### Rate Limiter Service (Port 5003)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Health check |
| POST | `/check` | Check rate limit |
| GET | `/status/:user_id` | Get user's rate status |
| GET | `/limits` | Get configured limits |
| DELETE | `/reset/:user_id` | Reset user's limits |

### Notification Service (Port 5001)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Health check |
| POST | `/notify` | Create notification |
| GET | `/notifications` | Get user's notifications |
| PUT | `/notifications/:id/read` | Mark as read |
| PUT | `/notifications/read-all` | Mark all as read |
| GET | `/notifications/count` | Get counts |

##  Distributed System Justification

This project satisfies the distributed systems requirements through:

1. **Microservices Architecture**: 6 independent services
2. **Docker Containers**: Each service isolated in its own container
3. **Docker Swarm Orchestration**: Production-grade orchestration
4. **Service Replication**: Rate limiter and notification services can be replicated
5. **Distributed State**: Redis ensures rate limiting works across replicas
6. **Internal DNS**: Services communicate via Docker's internal DNS
7. **Environment Configuration**: All config via environment variables

##  Author

**Student**: Zeitouni Aila 
**Group**: 341C3 
**Course**: SCD (Sisteme de Calcul Distribuite)

