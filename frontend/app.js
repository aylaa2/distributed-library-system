/**
 * DISTRIBUTED LIBRARY SYSTEM - FRONTEND
 * =======================================
 * Features:
 * - User authentication via Keycloak SSO
 * - Book catalog and borrowing
 * - Admin Panel for account & role management
 * - Rate limiting indicator
 * - Notifications
 */

// ============================================
// CONFIGURATION
// ============================================
const CONFIG = {
    KEYCLOAK_URL: 'http://localhost:8080',
    API: {
        BOOKS: 'http://localhost:5000',
        NOTIFICATIONS: 'http://localhost:5001',
        USERS: 'http://localhost:5002',
        RATE_LIMITER: 'http://localhost:5003'
    },
    REALM: 'library-realm',
    CLIENT_ID: 'library-client',
    CLIENT_SECRET: 'IMIvnRtHhOcxAnM33WaQWIWqwLxOM6GJ'
};

// ============================================
// STATE
// ============================================
let state = {
    user: null,
    token: localStorage.getItem('access_token'),
    intervals: {
        notifications: null,
        rateLimit: null,
        health: null
    }
};

// ============================================
// DOM ELEMENTS
// ============================================
const elements = {
    content: document.getElementById('content'),
    buttons: {
        login: document.getElementById('login-btn'),
        logout: document.getElementById('logout-btn'),
        catalog: document.getElementById('catalog-btn'),
        dashboard: document.getElementById('dashboard-btn'),
        admin: document.getElementById('admin-btn')
    }
};

// ============================================
// API SERVICE
// ============================================
const API = {
    async request(url, options = {}) {
        const config = {
            headers: {
                'Content-Type': 'application/json',
                ...(state.token && { 'Authorization': `Bearer ${state.token}` }),
                ...options.headers
            },
            ...options
        };
        try {
            const response = await fetch(url, config);
            const data = await response.json().catch(() => null);
            return { ok: response.ok, status: response.status, data };
        } catch (error) {
            return { ok: false, status: 0, data: { error: error.message } };
        }
    },

    // Books
    books: {
        getAll: (search = '') => API.request(`${CONFIG.API.BOOKS}/books${search ? `?search=${encodeURIComponent(search)}` : ''}`),
        borrow: (bookId) => API.request(`${CONFIG.API.BOOKS}/borrow`, { method: 'POST', body: JSON.stringify({ book_id: bookId }) }),
        return: (bookId) => API.request(`${CONFIG.API.BOOKS}/return`, { method: 'POST', body: JSON.stringify({ book_id: bookId }) })
    },

    // Loans
    loans: {
        getAll: () => API.request(`${CONFIG.API.BOOKS}/loans`)
    },

    // Users
    users: {
        sync: () => API.request(`${CONFIG.API.USERS}/sync`, { method: 'POST' }),
        getAll: (filters = {}) => {
            let url = `${CONFIG.API.USERS}/users`;
            const params = new URLSearchParams();
            if (filters.role) params.append('role', filters.role);
            if (filters.search) params.append('search', filters.search);
            if (params.toString()) url += `?${params}`;
            return API.request(url);
        },
        getStats: () => API.request(`${CONFIG.API.USERS}/stats`),
        updateRole: (userId, role) => API.request(`${CONFIG.API.USERS}/users/${userId}/role`, { 
            method: 'PUT', 
            body: JSON.stringify({ role }) 
        }),
        activate: (userId) => API.request(`${CONFIG.API.USERS}/users/${userId}/activate`, { method: 'PUT' }),
        deactivate: (userId) => API.request(`${CONFIG.API.USERS}/users/${userId}/deactivate`, { method: 'PUT' }),
        delete: (userId) => API.request(`${CONFIG.API.USERS}/users/${userId}`, { method: 'DELETE' })
    },

    // Notifications
    notifications: {
        getAll: (userId, limit = 10) => API.request(`${CONFIG.API.NOTIFICATIONS}/notifications?user_id=${userId}&limit=${limit}`),
        markAsRead: (id) => API.request(`${CONFIG.API.NOTIFICATIONS}/notifications/${id}/read`, { method: 'PUT' }),
        markAllAsRead: (userId) => API.request(`${CONFIG.API.NOTIFICATIONS}/notifications/read-all?user_id=${userId}`, { method: 'PUT' })
    },

    // Rate Limiter
    rateLimit: {
        getStatus: (userId, operation = 'borrow') => API.request(`${CONFIG.API.RATE_LIMITER}/status/${userId}?operation=${operation}`)
    }
};

// ============================================
// AUTHENTICATION
// ============================================
const Auth = {
    login() {
        const redirectUri = window.location.href.split('?')[0];
        window.location.href = `${CONFIG.KEYCLOAK_URL}/auth/realms/${CONFIG.REALM}/protocol/openid-connect/auth?client_id=${CONFIG.CLIENT_ID}&redirect_uri=${encodeURIComponent(redirectUri)}&response_type=code&scope=openid`;
    },

    async exchangeCode(code) {
        const redirectUri = window.location.href.split('?')[0];
        const params = new URLSearchParams({
            grant_type: 'authorization_code',
            client_id: CONFIG.CLIENT_ID,
            client_secret: CONFIG.CLIENT_SECRET,
            code,
            redirect_uri: redirectUri
        });
        try {
            const response = await fetch(`${CONFIG.KEYCLOAK_URL}/auth/realms/${CONFIG.REALM}/protocol/openid-connect/token`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                body: params
            });
            const data = await response.json();
            if (data.access_token) {
                state.token = data.access_token;
                localStorage.setItem('access_token', data.access_token);
                if (data.id_token) localStorage.setItem('id_token', data.id_token);
                window.history.replaceState({}, document.title, '/');
                return true;
            }
        } catch (e) {
            console.error('Token exchange failed:', e);
        }
        return false;
    },

    logout() {
        const idToken = localStorage.getItem('id_token');
        Object.values(state.intervals).forEach(i => i && clearInterval(i));
        state.token = null;
        state.user = null;
        localStorage.removeItem('access_token');
        localStorage.removeItem('id_token');
        const redirectUri = window.location.href.split('?')[0];
        window.location.href = `${CONFIG.KEYCLOAK_URL}/auth/realms/${CONFIG.REALM}/protocol/openid-connect/logout?post_logout_redirect_uri=${encodeURIComponent(redirectUri)}${idToken ? `&id_token_hint=${idToken}` : `&client_id=${CONFIG.CLIENT_ID}`}`;
    },

    extractUserFromToken() {
        if (!state.token) return null;
        try {
            const payload = JSON.parse(atob(state.token.split('.')[1]));
            return {
                keycloak_id: payload.sub,
                username: payload.preferred_username || 'User',
                email: payload.email || '',
                role: 'reader'
            };
        } catch (e) {
            return null;
        }
    },

    async syncUser() {
        if (!state.token) return false;
        const response = await API.users.sync();
        if (response.ok && response.data?.user) {
            state.user = response.data.user;
            return true;
        }
        state.user = this.extractUserFromToken();
        return !!state.user;
    }
};

// ============================================
// UI HELPERS
// ============================================
const UI = {
    escapeHtml(text) {
        if (!text) return '';
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    },

    showLoading() {
        elements.content.innerHTML = '<div class="loading"><div class="loading-spinner"></div><p>Loading...</p></div>';
    },

    showError(message) {
        elements.content.innerHTML = `<div class="error-box"><strong>❌ Error:</strong> ${message}</div>`;
    },

    updateAuthUI(isLoggedIn) {
        const { buttons } = elements;
        if (buttons.login) buttons.login.style.display = isLoggedIn ? 'none' : 'inline-flex';
        if (buttons.logout) buttons.logout.style.display = isLoggedIn ? 'inline-flex' : 'none';
        if (buttons.catalog) buttons.catalog.style.display = isLoggedIn ? 'inline-flex' : 'none';
        if (buttons.dashboard) buttons.dashboard.style.display = isLoggedIn ? 'inline-flex' : 'none';
        
        // Show admin button for admin AND librarian roles
        if (buttons.admin) {
            const canAdmin = isLoggedIn && state.user && ['admin', 'librarian'].includes(state.user.role);
            buttons.admin.style.display = canAdmin ? 'inline-flex' : 'none';
        }

        const rateLimitBar = document.getElementById('rate-limit-bar');
        const notifBell = document.getElementById('notification-bell');
        if (rateLimitBar) rateLimitBar.style.display = isLoggedIn ? 'block' : 'none';
        if (notifBell) notifBell.style.display = isLoggedIn ? 'block' : 'none';
    },

    updateUserInfo() {
        const userInfoDiv = document.getElementById('user-info');
        if (userInfoDiv && state.user) {
            const roleColors = { admin: '#ef4444', librarian: '#f59e0b', reader: '#3b82f6' };
            userInfoDiv.innerHTML = `
                <span style="margin-right: 10px;">👤 ${this.escapeHtml(state.user.username)}</span>
                <span style="background: ${roleColors[state.user.role] || '#3b82f6'}; padding: 2px 8px; border-radius: 10px; font-size: 12px; color: white;">${state.user.role.toUpperCase()}</span>
            `;
        }
    }
};

// ============================================
// VIEWS
// ============================================
const Views = {
    // ============ CATALOG VIEW ============
    async showCatalog() {
        UI.showLoading();
        const response = await API.books.getAll();
        if (!response.ok) {
            UI.showError(`Failed to load books: ${response.data?.error || 'Unknown error'}`);
            return;
        }

        const books = Array.isArray(response.data) ? response.data : (response.data?.books || []);
        
        elements.content.innerHTML = `
            <div class="catalog-header">
                <h2>📖 Book Catalog</h2>
                <div class="search-box">
                    <input type="text" id="search-input" placeholder="Search books..." onkeyup="if(event.key==='Enter')performSearch()">
                    <button class="btn btn-primary" onclick="performSearch()">Search</button>
                </div>
            </div>
            ${books.length === 0 ? '<p class="notif-empty">No books found.</p>' : `
                <div class="book-grid">
                    ${books.map(book => `
                        <div class="book-card">
                            <div class="book-title">${UI.escapeHtml(book.title)}</div>
                            <div class="book-author">by ${UI.escapeHtml(book.author)}</div>
                            ${book.isbn ? `<p style="font-size: 0.8rem; color: #64748b;">ISBN: ${UI.escapeHtml(book.isbn)}</p>` : ''}
                            <div class="book-availability">
                                <span class="copies-badge ${book.available_copies > 0 ? 'available' : 'unavailable'}">
                                    ${book.available_copies > 0 ? `✅ ${book.available_copies}/${book.total_copies}` : '❌ Unavailable'}
                                </span>
                                ${book.available_copies > 0 
                                    ? `<button class="btn btn-success" onclick="borrowBook(${book.id})">📚 Borrow</button>`
                                    : `<button class="btn" disabled style="opacity: 0.5;">Unavailable</button>`
                                }
                            </div>
                        </div>
                    `).join('')}
                </div>
            `}
        `;
    },

    // ============ DASHBOARD VIEW ============
    async showDashboard() {
        if (!state.user) await Auth.syncUser();
        if (!state.user) { UI.showError('Please login first.'); return; }

        UI.showLoading();
        const [loansRes, notifsRes] = await Promise.all([
            API.loans.getAll(),
            API.notifications.getAll(state.user.keycloak_id, 5)
        ]);

        const loans = loansRes.ok ? (loansRes.data?.loans || []) : [];
        const notifications = notifsRes.ok ? (notifsRes.data?.notifications || []) : [];
        const activeLoans = loans.filter(l => l.status === 'ACTIVE');

        elements.content.innerHTML = `
            <h2>📊 My Dashboard</h2>
            <div class="dashboard-grid">
                <div class="dashboard-card">
                    <div class="dashboard-card-header">👤 My Profile</div>
                    <div class="dashboard-card-content">
                        <div class="stat-grid">
                            <div class="stat-item"><div class="stat-value">${activeLoans.length}</div><div class="stat-label">Active Loans</div></div>
                            <div class="stat-item"><div class="stat-value">${loans.length}</div><div class="stat-label">Total Loans</div></div>
                        </div>
                        <p><strong>Username:</strong> ${UI.escapeHtml(state.user.username)}</p>
                        <p><strong>Email:</strong> ${UI.escapeHtml(state.user.email || 'N/A')}</p>
                        <p><strong>Role:</strong> <span class="status-badge active">${state.user.role}</span></p>
                    </div>
                </div>
                <div class="dashboard-card">
                    <div class="dashboard-card-header">📚 My Active Loans</div>
                    <div class="dashboard-card-content">
                        ${activeLoans.length === 0 ? '<p class="notif-empty">No active loans.</p>' : activeLoans.map(loan => `
                            <div class="loan-item">
                                <div class="loan-info">
                                    <h4>${UI.escapeHtml(loan.book?.title || 'Book #' + loan.book_id)}</h4>
                                    <p>Borrowed: ${loan.borrow_date ? new Date(loan.borrow_date).toLocaleDateString() : 'N/A'}</p>
                                </div>
                                <button class="btn btn-primary" onclick="returnBook(${loan.book_id})">Return</button>
                            </div>
                        `).join('')}
                    </div>
                </div>
            </div>
        `;
    },

    // ============ ADMIN PANEL VIEW ============
    async showAdminPanel() {
        if (!state.user || !['admin', 'librarian'].includes(state.user.role)) {
            UI.showError('Access denied. Admin or Librarian role required.');
            return;
        }

        UI.showLoading();
        const [usersRes, statsRes] = await Promise.all([
            API.users.getAll(),
            API.users.getStats()
        ]);

        if (!usersRes.ok) {
            UI.showError('Failed to load users.');
            return;
        }

        const users = usersRes.data?.users || [];
        const stats = statsRes.data || {};
        const isAdmin = state.user.role === 'admin';

        elements.content.innerHTML = `
            <h2>⚙️ Admin Panel - Gestionare Conturi și Roluri</h2>
            
            <!-- Statistics Cards -->
            <div class="dashboard-grid" style="margin-bottom: 2rem;">
                <div class="dashboard-card">
                    <div class="dashboard-card-header">📊 Statistici Utilizatori</div>
                    <div class="dashboard-card-content">
                        <div class="stat-grid">
                            <div class="stat-item">
                                <div class="stat-value">${stats.total_users || 0}</div>
                                <div class="stat-label">Total</div>
                            </div>
                            <div class="stat-item">
                                <div class="stat-value" style="color: #22c55e;">${stats.active_users || stats.total_users || 0}</div>
                                <div class="stat-label">Activi</div>
                            </div>
                            <div class="stat-item">
                                <div class="stat-value" style="color: #ef4444;">${stats.inactive_users || 0}</div>
                                <div class="stat-label">Inactivi</div>
                            </div>
                        </div>
                    </div>
                </div>
                <div class="dashboard-card">
                    <div class="dashboard-card-header">👥 Distribuție Roluri</div>
                    <div class="dashboard-card-content">
                        <div class="stat-grid">
                            <div class="stat-item">
                                <div class="stat-value" style="color: #ef4444;">${stats.by_role?.admin || 0}</div>
                                <div class="stat-label">Admini</div>
                            </div>
                            <div class="stat-item">
                                <div class="stat-value" style="color: #f59e0b;">${stats.by_role?.librarian || 0}</div>
                                <div class="stat-label">Bibliotecari</div>
                            </div>
                            <div class="stat-item">
                                <div class="stat-value" style="color: #3b82f6;">${stats.by_role?.reader || 0}</div>
                                <div class="stat-label">Cititori</div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            <!-- Role Legend -->
            <div class="dashboard-card" style="margin-bottom: 1rem;">
                <div class="dashboard-card-header">🔑 Ierarhie Roluri</div>
                <div class="dashboard-card-content" style="display: flex; gap: 2rem; flex-wrap: wrap;">
                    <div>
                        <span style="background: #ef4444; color: white; padding: 4px 12px; border-radius: 20px; font-weight: bold;">ADMIN</span>
                        <span style="margin-left: 10px; color: #64748b;">Acces complet - gestionează utilizatori și roluri</span>
                    </div>
                    <div>
                        <span style="background: #f59e0b; color: white; padding: 4px 12px; border-radius: 20px; font-weight: bold;">LIBRARIAN</span>
                        <span style="margin-left: 10px; color: #64748b;">Gestionează cărți și împrumuturi</span>
                    </div>
                    <div>
                        <span style="background: #3b82f6; color: white; padding: 4px 12px; border-radius: 20px; font-weight: bold;">READER</span>
                        <span style="margin-left: 10px; color: #64748b;">Poate împrumuta și returna cărți</span>
                    </div>
                </div>
            </div>

            <!-- Filter Bar -->
            <div class="dashboard-card" style="margin-bottom: 1rem;">
                <div class="dashboard-card-content" style="display: flex; gap: 1rem; align-items: center; flex-wrap: wrap;">
                    <input type="text" id="user-search" placeholder="Caută utilizator..." style="padding: 8px 12px; border: 1px solid #e2e8f0; border-radius: 8px; width: 200px;">
                    <select id="role-filter" style="padding: 8px 12px; border: 1px solid #e2e8f0; border-radius: 8px;">
                        <option value="">Toate rolurile</option>
                        <option value="admin">Admin</option>
                        <option value="librarian">Librarian</option>
                        <option value="reader">Reader</option>
                    </select>
                    <button class="btn btn-primary" onclick="filterUsers()">🔍 Filtrează</button>
                    <button class="btn" onclick="Views.showAdminPanel()">🔄 Refresh</button>
                </div>
            </div>

            <!-- Users Table -->
            <div class="dashboard-card">
                <div class="dashboard-card-header">👥 Gestionare Conturi (${users.length} utilizatori)</div>
                <div class="dashboard-card-content" style="overflow-x: auto;">
                    <table class="user-table" style="width: 100%; border-collapse: collapse;">
                        <thead>
                            <tr style="background: #f8fafc; border-bottom: 2px solid #e2e8f0;">
                                <th style="padding: 12px; text-align: left;">ID</th>
                                <th style="padding: 12px; text-align: left;">Username</th>
                                <th style="padding: 12px; text-align: left;">Email</th>
                                <th style="padding: 12px; text-align: left;">Rol</th>
                                <th style="padding: 12px; text-align: left;">Status</th>
                                <th style="padding: 12px; text-align: left;">Înregistrat</th>
                                ${isAdmin ? '<th style="padding: 12px; text-align: center;">Acțiuni</th>' : ''}
                            </tr>
                        </thead>
                        <tbody>
                            ${users.map(user => {
                                const isSelf = user.keycloak_id === state.user.keycloak_id;
                                const roleColors = { admin: '#ef4444', librarian: '#f59e0b', reader: '#3b82f6' };
                                const isActive = user.is_active !== false;
                                return `
                                    <tr style="border-bottom: 1px solid #e2e8f0; ${!isActive ? 'opacity: 0.6; background: #fef2f2;' : ''}">
                                        <td style="padding: 12px; font-family: monospace; font-size: 0.8rem;">#${user.id}</td>
                                        <td style="padding: 12px; font-weight: 500;">
                                            ${UI.escapeHtml(user.username)}
                                            ${isSelf ? '<span style="background: #22c55e; color: white; padding: 2px 6px; border-radius: 4px; font-size: 0.7rem; margin-left: 8px;">TU</span>' : ''}
                                        </td>
                                        <td style="padding: 12px; color: #64748b;">${UI.escapeHtml(user.email || 'N/A')}</td>
                                        <td style="padding: 12px;">
                                            ${isAdmin && !isSelf ? `
                                                <select class="role-select" onchange="updateUserRole('${user.keycloak_id}', this.value)" style="padding: 6px 10px; border: 1px solid #e2e8f0; border-radius: 6px; background: ${roleColors[user.role]}20;">
                                                    <option value="reader" ${user.role === 'reader' ? 'selected' : ''}>📖 Reader</option>
                                                    <option value="librarian" ${user.role === 'librarian' ? 'selected' : ''}>📚 Librarian</option>
                                                    <option value="admin" ${user.role === 'admin' ? 'selected' : ''}>👑 Admin</option>
                                                </select>
                                            ` : `
                                                <span style="background: ${roleColors[user.role]}; color: white; padding: 4px 10px; border-radius: 20px; font-size: 0.85rem;">${user.role.toUpperCase()}</span>
                                            `}
                                        </td>
                                        <td style="padding: 12px;">
                                            <span style="background: ${isActive ? '#22c55e' : '#ef4444'}; color: white; padding: 4px 10px; border-radius: 20px; font-size: 0.85rem;">
                                                ${isActive ? '✅ Activ' : '❌ Inactiv'}
                                            </span>
                                        </td>
                                        <td style="padding: 12px; color: #64748b; font-size: 0.85rem;">
                                            ${user.created_at ? new Date(user.created_at).toLocaleDateString('ro-RO') : 'N/A'}
                                        </td>
                                        ${isAdmin ? `
                                            <td style="padding: 12px; text-align: center;">
                                                ${!isSelf ? `
                                                    <div style="display: flex; gap: 4px; justify-content: center;">
                                                        ${isActive 
                                                            ? `<button class="btn" onclick="deactivateUser('${user.keycloak_id}')" title="Dezactivează" style="padding: 6px 10px; background: #fef3c7; border: 1px solid #f59e0b;">🚫</button>`
                                                            : `<button class="btn" onclick="activateUser('${user.keycloak_id}')" title="Activează" style="padding: 6px 10px; background: #dcfce7; border: 1px solid #22c55e;">✅</button>`
                                                        }
                                                        <button class="btn btn-danger" onclick="deleteUser('${user.keycloak_id}')" title="Șterge" style="padding: 6px 10px;">🗑️</button>
                                                    </div>
                                                ` : '<span style="color: #94a3b8;">-</span>'}
                                            </td>
                                        ` : ''}
                                    </tr>
                                `;
                            }).join('')}
                        </tbody>
                    </table>
                </div>
            </div>
        `;
    }
};

// ============================================
// BACKGROUND TASKS
// ============================================
const BackgroundTasks = {
    start() {
        this.updateRateLimit();
        this.updateNotifications();
        this.checkHealth();
        state.intervals.rateLimit = setInterval(() => this.updateRateLimit(), 5000);
        state.intervals.notifications = setInterval(() => this.updateNotifications(), 10000);
        state.intervals.health = setInterval(() => this.checkHealth(), 30000);
    },

    async updateRateLimit() {
        if (!state.user?.keycloak_id) return;
        const response = await API.rateLimit.getStatus(state.user.keycloak_id);
        if (!response.ok) return;

        const { percentage_used = 0, current_count = 0, max_requests = 5 } = response.data;
        const fill = document.getElementById('rate-limit-fill');
        const count = document.getElementById('rate-limit-count');
        const status = document.getElementById('rate-limit-status');

        if (fill && count && status) {
            fill.style.width = `${percentage_used}%`;
            fill.classList.remove('warning', 'danger');
            status.classList.remove('warning', 'blocked');
            
            if (percentage_used >= 90) {
                fill.classList.add('danger');
                status.classList.add('blocked');
                status.textContent = 'LIMIT!';
            } else if (percentage_used >= 70) {
                fill.classList.add('warning');
                status.classList.add('warning');
                status.textContent = 'Warning';
            } else {
                status.textContent = 'OK';
            }
            count.textContent = `${current_count}/${max_requests}`;
        }
    },

    async updateNotifications() {
        if (!state.user?.keycloak_id) return;
        const response = await API.notifications.getAll(state.user.keycloak_id, 10);
        if (!response.ok) return;

        const badge = document.getElementById('notif-badge');
        if (badge) {
            const unread = response.data.unread_count || 0;
            badge.textContent = unread;
            badge.style.display = unread > 0 ? 'flex' : 'none';
        }

        const list = document.getElementById('notif-list');
        if (list) {
            const notifications = response.data.notifications || [];
            list.innerHTML = notifications.length === 0 
                ? '<p class="notif-empty">No notifications</p>'
                : notifications.map(n => `
                    <div class="notif-item ${n.read ? '' : 'unread'}" onclick="markNotificationRead(${n.id})">
                        <div class="notif-item-title">${UI.escapeHtml(n.title || 'Notification')}</div>
                        <div class="notif-item-message">${UI.escapeHtml(n.message)}</div>
                        <div class="notif-item-time">${n.time_ago || ''}</div>
                    </div>
                `).join('');
        }
    },

    async checkHealth() {
        const services = [
            { id: 'status-book', url: CONFIG.API.BOOKS },
            { id: 'status-notif', url: CONFIG.API.NOTIFICATIONS },
            { id: 'status-rate', url: CONFIG.API.RATE_LIMITER },
            { id: 'status-user', url: CONFIG.API.USERS }
        ];
        for (const s of services) {
            const el = document.getElementById(s.id);
            if (!el) continue;
            try {
                const r = await fetch(s.url, { signal: AbortSignal.timeout(3000) });
                el.classList.toggle('online', r.ok);
                el.classList.toggle('offline', !r.ok);
            } catch {
                el.classList.add('offline');
                el.classList.remove('online');
            }
        }
    }
};

// ============================================
// GLOBAL HANDLERS
// ============================================

// Book actions
window.borrowBook = async function(bookId) {
    if (!state.token) { alert('Please login first'); return; }
    const response = await API.books.borrow(bookId);
    if (response.status === 429) {
        alert('⚠️ Rate limit exceeded! Please wait.');
    } else if (response.ok) {
        alert(`✅ ${response.data.message}`);
        Views.showCatalog();
    } else {
        alert(`❌ ${response.data?.error || 'Error'}`);
    }
    BackgroundTasks.updateRateLimit();
    BackgroundTasks.updateNotifications();
};

window.returnBook = async function(bookId) {
    const response = await API.books.return(bookId);
    if (response.ok) {
        alert(`✅ ${response.data.message}`);
        Views.showDashboard();
    } else {
        alert(`❌ ${response.data?.error || 'Error'}`);
    }
    BackgroundTasks.updateNotifications();
};

window.performSearch = async function() {
    const term = document.getElementById('search-input')?.value || '';
    const response = await API.books.getAll(term);
    if (!response.ok) return;
    
    const books = Array.isArray(response.data) ? response.data : (response.data?.books || []);
    const grid = document.querySelector('.book-grid');
    if (!grid) return;

    grid.innerHTML = books.length === 0 
        ? '<p class="notif-empty" style="grid-column: 1/-1;">No books found.</p>'
        : books.map(book => `
            <div class="book-card">
                <div class="book-title">${UI.escapeHtml(book.title)}</div>
                <div class="book-author">by ${UI.escapeHtml(book.author)}</div>
                <div class="book-availability">
                    <span class="copies-badge ${book.available_copies > 0 ? 'available' : 'unavailable'}">
                        ${book.available_copies > 0 ? `✅ ${book.available_copies}` : '❌'}
                    </span>
                    ${book.available_copies > 0 
                        ? `<button class="btn btn-success" onclick="borrowBook(${book.id})">📚 Borrow</button>`
                        : `<button class="btn" disabled style="opacity: 0.5;">Unavailable</button>`}
                </div>
            </div>
        `).join('');
};

// Admin actions
window.updateUserRole = async function(userId, newRole) {
    const response = await API.users.updateRole(userId, newRole);
    if (response.ok) {
        alert(`✅ Rol actualizat: ${newRole}`);
    } else {
        alert(`❌ ${response.data?.error || 'Error'}`);
        Views.showAdminPanel();
    }
};

window.activateUser = async function(userId) {
    if (!confirm('Activezi acest cont?')) return;
    const response = await API.users.activate(userId);
    if (response.ok) {
        alert('✅ Cont activat');
        Views.showAdminPanel();
    } else {
        alert(`❌ ${response.data?.error || 'Error'}`);
    }
};

window.deactivateUser = async function(userId) {
    if (!confirm('Dezactivezi acest cont? Utilizatorul nu va mai putea accesa sistemul.')) return;
    const response = await API.users.deactivate(userId);
    if (response.ok) {
        alert('✅ Cont dezactivat');
        Views.showAdminPanel();
    } else {
        alert(`❌ ${response.data?.error || 'Error'}`);
    }
};

window.deleteUser = async function(userId) {
    if (!confirm('⚠️ ATENȚIE: Ștergi permanent acest utilizator? Această acțiune nu poate fi anulată!')) return;
    const response = await API.users.delete(userId);
    if (response.ok) {
        alert('✅ Utilizator șters');
        Views.showAdminPanel();
    } else {
        alert(`❌ ${response.data?.error || 'Error'}`);
    }
};

window.filterUsers = async function() {
    const search = document.getElementById('user-search')?.value || '';
    const role = document.getElementById('role-filter')?.value || '';
    const response = await API.users.getAll({ search, role });
    if (response.ok) {
        // Re-render table with filtered users
        Views.showAdminPanel();
    }
};

// Notifications
window.markNotificationRead = async function(id) {
    await API.notifications.markAsRead(id);
    BackgroundTasks.updateNotifications();
};

window.markAllNotificationsRead = async function() {
    if (!state.user?.keycloak_id) return;
    await API.notifications.markAllAsRead(state.user.keycloak_id);
    BackgroundTasks.updateNotifications();
};

window.toggleNotificationDropdown = function() {
    const dropdown = document.getElementById('notif-dropdown');
    if (dropdown) dropdown.style.display = dropdown.style.display === 'none' ? 'block' : 'none';
};

// ============================================
// EVENT LISTENERS
// ============================================
document.addEventListener('DOMContentLoaded', async () => {
    const urlParams = new URLSearchParams(window.location.search);
    const code = urlParams.get('code');

    if (code) {
        if (await Auth.exchangeCode(code)) {
            await Auth.syncUser();
            UI.updateAuthUI(true);
            UI.updateUserInfo();
            BackgroundTasks.start();
        }
    } else if (state.token) {
        await Auth.syncUser();
        UI.updateAuthUI(true);
        UI.updateUserInfo();
        BackgroundTasks.start();
    }

    BackgroundTasks.checkHealth();
});

elements.buttons.login?.addEventListener('click', Auth.login);
elements.buttons.logout?.addEventListener('click', Auth.logout);
elements.buttons.catalog?.addEventListener('click', () => Views.showCatalog());
elements.buttons.dashboard?.addEventListener('click', () => Views.showDashboard());
elements.buttons.admin?.addEventListener('click', () => Views.showAdminPanel());

document.getElementById('notif-toggle')?.addEventListener('click', toggleNotificationDropdown);
document.getElementById('mark-all-read')?.addEventListener('click', markAllNotificationsRead);

document.addEventListener('click', (e) => {
    const bell = document.getElementById('notification-bell');
    const dropdown = document.getElementById('notif-dropdown');
    if (bell && dropdown && !bell.contains(e.target)) dropdown.style.display = 'none';
});