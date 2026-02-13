-- ============================================
-- DISTRIBUTED LIBRARY SYSTEM - DATABASE SCHEMA
-- ============================================

-- 1. Stergem tabelele vechi daca exista
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS reservations;
DROP TABLE IF EXISTS loans;
DROP TABLE IF EXISTS books;
DROP TABLE IF EXISTS users;

-- 2. Creare tabele

-- USERS - Utilizatori sincronizati din Keycloak
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    keycloak_id VARCHAR(255) UNIQUE NOT NULL,
    username VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL,
    role VARCHAR(50) NOT NULL DEFAULT 'reader',
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- BOOKS - Catalogul de carti
CREATE TABLE books (
    id SERIAL PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    author VARCHAR(255) NOT NULL,
    isbn VARCHAR(50),
    available_copies INT DEFAULT 1,
    total_copies INT DEFAULT 1
);

-- LOANS - Imprumuturi
CREATE TABLE loans (
    id SERIAL PRIMARY KEY,
    book_id INT REFERENCES books(id) ON DELETE CASCADE,
    user_id VARCHAR(255) NOT NULL,
    borrow_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    return_date TIMESTAMP,
    status VARCHAR(20) DEFAULT 'ACTIVE'
);

-- RESERVATIONS - Rezervari (optional)
CREATE TABLE reservations (
    id SERIAL PRIMARY KEY,
    book_id INT REFERENCES books(id) ON DELETE CASCADE,
    user_id VARCHAR(255) NOT NULL,
    reservation_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(20) DEFAULT 'PENDING'
);

-- NOTIFICATIONS - Notificari
CREATE TABLE notifications (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(255) NOT NULL,
    title VARCHAR(255),
    message TEXT NOT NULL,
    type VARCHAR(50) DEFAULT 'INFO',
    read BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. Indexuri pentru performanta
CREATE INDEX idx_users_keycloak_id ON users(keycloak_id);
CREATE INDEX idx_loans_user_id ON loans(user_id);
CREATE INDEX idx_loans_status ON loans(status);
CREATE INDEX idx_notifications_user_id ON notifications(user_id);

-- 4. Date de test - Carti
INSERT INTO books (title, author, isbn, available_copies, total_copies) VALUES 
('Marele Gatsby', 'F. Scott Fitzgerald', '978-0-7432-7356-5', 5, 5),
('1984', 'George Orwell', '978-0-452-28423-4', 3, 3),
('Mandrie si Prejudecata', 'Jane Austen', '978-0-14-143951-8', 2, 2),
('Crimă și pedeapsă', 'Fyodor Dostoevsky', '978-0-14-044913-6', 4, 4),
('Don Quijote', 'Miguel de Cervantes', '978-0-06-093434-7', 2, 2),
('Război și pace', 'Leo Tolstoy', '978-0-14-044793-4', 3, 3),
('Hamlet', 'William Shakespeare', '978-0-7432-7712-9', 5, 5),
('Ulise', 'James Joyce', '978-0-39-433405-2', 1, 1),
('Ion', 'Liviu Rebreanu', '978-973-46-0112-3', 4, 4),
('Enigma Otiliei', 'George Calinescu', '978-973-46-0234-2', 3, 3);

-- 5. Verificare
SELECT 'users' as table_name, COUNT(*) as count FROM users
UNION ALL
SELECT 'books', COUNT(*) FROM books
UNION ALL
SELECT 'loans', COUNT(*) FROM loans
UNION ALL
SELECT 'notifications', COUNT(*) FROM notifications;