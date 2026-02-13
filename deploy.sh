#!/bin/bash


set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}"
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║        DISTRIBUTED LIBRARY MANAGEMENT SYSTEM                 ║"
echo "║             Deployment Script                                ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo -e "${NC}"

# Function to check if a command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Check Docker
if ! command_exists docker; then
    echo -e "${RED} Docker is not installed. Please install Docker first.${NC}"
    exit 1
fi

if ! docker info > /dev/null 2>&1; then
    echo -e "${RED} Docker is not running. Please start Docker Desktop.${NC}"
    exit 1
fi

echo -e "${GREEN} Docker is running${NC}"

# Ask for deployment mode
echo ""
echo -e "${YELLOW}Select deployment mode:${NC}"
echo "1) Docker Compose (Local Development)"
echo "2) Docker Swarm (Production-like)"
read -p "Enter choice [1/2]: " mode

if [ "$mode" == "2" ]; then
    
    echo ""
    echo -e "${BLUE}=== SWARM DEPLOYMENT ===${NC}"
    
    # Initialize Swarm
    echo -e "${YELLOW}Step 1: Initializing Swarm...${NC}"
    if docker node ls > /dev/null 2>&1; then
        echo -e "${GREEN} Swarm already active${NC}"
    else
        docker swarm init
        echo -e "${GREEN} Swarm initialized${NC}"
    fi
    
    # Create network
    echo -e "${YELLOW}Step 2: Creating overlay network...${NC}"
    if docker network ls | grep -q library-net; then
        echo -e "${GREEN} Network 'library-net' already exists${NC}"
    else
        docker network create --driver overlay library-net
        echo -e "${GREEN} Network created${NC}"
    fi
    
    # Build images
    echo ""
    echo -e "${YELLOW}Step 3: Building Docker images...${NC}"
    
    services=("book-service" "user-service" "notification-service" "rate-limiter-service" "frontend")
    for service in "${services[@]}"; do
        echo -e "Building ${BLUE}$service${NC}..."
        docker build -t library-$service:latest ./$service
        echo -e "${GREEN} $service built${NC}"
    done
    
    # Remove old stack
    echo ""
    echo -e "${YELLOW}Step 4: Removing old stack (if exists)...${NC}"
    docker stack rm library_stack 2>/dev/null || true
    sleep 10
    
    # Deploy stack
    echo -e "${YELLOW}Step 5: Deploying stack...${NC}"
    docker stack deploy -c docker-stack.yml library_stack
    echo -e "${GREEN} Stack deployed${NC}"
    
    # Wait for services
    echo ""
    echo -e "${YELLOW}Step 6: Waiting for services to start (30s)...${NC}"
    for i in {1..30}; do
        echo -n "."
        sleep 1
    done
    echo ""
    
    # Show services
    echo ""
    echo -e "${BLUE}=== SERVICE STATUS ===${NC}"
    docker service ls
    
else
   
    echo ""
    echo -e "${BLUE}=== DOCKER COMPOSE DEPLOYMENT ===${NC}"
    
    # Stop existing containers
    echo -e "${YELLOW}Step 1: Stopping existing containers...${NC}"
    docker-compose down -v 2>/dev/null || true
    
    # Build and start
    echo -e "${YELLOW}Step 2: Building and starting services...${NC}"
    docker-compose up --build -d
    
    # Wait for services
    echo ""
    echo -e "${YELLOW}Step 3: Waiting for services to start (20s)...${NC}"
    sleep 20
    
    # Show status
    echo ""
    echo -e "${BLUE}=== SERVICE STATUS ===${NC}"
    docker-compose ps
fi


echo ""
echo -e "${GREEN}"
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║        DEPLOYMENT COMPLETE!                                  ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo -e "${NC}"

echo ""
echo -e "${BLUE}=== ACCESS URLS ===${NC}"
echo -e "Frontend:           ${GREEN}http://localhost:3000${NC}"
echo -e "Keycloak Admin:     ${GREEN}http://localhost:8080/auth/admin${NC}"
echo -e "Book Service API:   ${GREEN}http://localhost:5000${NC}"
echo -e "Notification API:   ${GREEN}http://localhost:5001${NC}"
echo -e "User Service API:   ${GREEN}http://localhost:5002${NC}"
echo -e "Rate Limiter API:   ${GREEN}http://localhost:5003${NC}"

echo ""
echo -e "${YELLOW}=== KEYCLOAK SETUP (REQUIRED) ===${NC}"
echo "1. Go to http://localhost:8080/auth/admin"
echo "2. Login with: admin / admin"
echo "3. Create a new Realm: 'library-realm'"
echo "4. Create a Client: 'library-client'"
echo "   - Client authentication: ON"
echo "   - Valid redirect URIs: http://localhost:3000/*"
echo "5. Copy the Client Secret from Credentials tab"
echo "6. Update CLIENT_SECRET in frontend/app.js"
echo "7. Create a test user in the realm"

echo ""
echo -e "${BLUE}=== TESTING THE ADVANCED FEATURES ===${NC}"
echo ""
echo -e "${GREEN}1. RATE LIMITER TEST:${NC}"
echo "   - Login and try to borrow books rapidly"
echo "   - Watch the rate limit bar at the top"
echo "   - After 5 borrow attempts in 60s, you'll be blocked"
echo ""
echo -e "${GREEN}2. NOTIFICATION SERVICE TEST:${NC}"
echo "   - Borrow a book -> Get notification"
echo "   - Return a book -> Get notification"
echo "   - Click the bell icon to see all notifications"
echo "   - Mark as read functionality"

echo ""
echo -e "${YELLOW}Press Enter to view logs (Ctrl+C to exit)...${NC}"
read

if [ "$mode" == "2" ]; then
    docker service logs -f library_stack_book-service
else
    docker-compose logs -f
fi