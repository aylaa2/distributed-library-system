import os
import unittest
from unittest.mock import patch
from sqlalchemy import create_engine

# =================================================================
# 1. PREVENT DNS ERRORS ON IMPORT
# =================================================================
os.environ['DB_HOST'] = 'localhost'
os.environ['DB_USER'] = 'test'
os.environ['DB_PASSWORD'] = 'test'
os.environ['DB_NAME'] = 'test_db'

from app import app, User, extract_role_from_token, db

class TestUserService(unittest.TestCase):

    def setUp(self):
        """Setup runs before every test"""
        
        # 2. CONFIGURE SQLITE
        app.config['TESTING'] = True
        app.config['SQLALCHEMY_DATABASE_URI'] = "sqlite:///:memory:"
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {} 

        # 3. ACTIVATE CONTEXT
        self.app_context = app.app_context()
        self.app_context.push()

        # 4. === FORCE INJECT SQLITE ENGINE ===
        # Instead of asking Flask to read the config (which is failing),
        # we manually create a SQLite engine and jam it into the extension.
        # This guarantees it uses SQLite and ignores Postgres entirely.
        
        # Create a fresh SQLite engine
        test_engine = create_engine("sqlite:///:memory:")
        
        # Force the app to use this engine for the default bind (None)
        if 'sqlalchemy' in app.extensions:
            # We clear the old Postgres engine and inject our new one
            app.extensions['sqlalchemy'].engines.clear()
            app.extensions['sqlalchemy'].engines[None] = test_engine

        # 5. CREATE TABLES
        # Now create_all() will use the engine we just injected
        db.create_all()
        
        self.client = app.test_client()

    def tearDown(self):
        """Clean up after every test"""
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    # ============================================
    # 1. TEST BUSINESS LOGIC
    # ============================================

    def test_role_hierarchy(self):
        """Test that Admin > Librarian > Reader"""
        admin = User(username="admin", role="admin", keycloak_id="1")
        librarian = User(username="lib", role="librarian", keycloak_id="2")
        reader = User(username="read", role="reader", keycloak_id="3")

        self.assertTrue(admin.has_role("admin"))
        self.assertTrue(admin.has_role("librarian"))
        self.assertTrue(admin.has_role("reader"))

        self.assertFalse(librarian.has_role("admin"))
        self.assertTrue(librarian.has_role("librarian"))

        self.assertFalse(reader.has_role("librarian"))

    def test_extract_role_logic(self):
        """Test parsing roles from complex Keycloak token structure"""
        
        claims_admin = {
            "realm_access": {"roles": ["default-roles", "admin"]},
            "resource_access": {}
        }
        self.assertEqual(extract_role_from_token(claims_admin), "admin")

        claims_lib = {
            "realm_access": {"roles": []},
            "resource_access": {
                "library-client": {"roles": ["librarian"]}
            }
        }
        self.assertEqual(extract_role_from_token(claims_lib), "librarian")

        claims_basic = {"realm_access": {"roles": []}}
        self.assertEqual(extract_role_from_token(claims_basic), "reader")

    # ============================================
    # 2. TEST API ENDPOINTS
    # ============================================

    @patch('app.User.query')
    @patch('app.extract_token_claims')
    def test_profile_endpoint_success(self, mock_extract, mock_query):
        """Test GET /profile with a valid token"""
        
        mock_extract.return_value = {
            'sub': '123-abc', 
            'name': 'John Doe', 
            'resource_access': {}
        }

        mock_user = User(id=1, keycloak_id='123-abc', username='John', email='john@test.com', role='reader')
        mock_query.filter_by.return_value.first.return_value = mock_user

        response = self.client.get('/profile', headers={'Authorization': 'Bearer valid-token'})

        self.assertEqual(response.status_code, 200)
        self.assertIn('John', str(response.data))

    @patch('app.extract_token_claims')
    def test_profile_endpoint_no_auth(self, mock_extract):
        """Test GET /profile without token"""
        mock_extract.return_value = None

        response = self.client.get('/profile')
        self.assertEqual(response.status_code, 401)

    @patch('app.db.session')
    @patch('app.User.query')
    @patch('app.extract_token_claims')
    def test_sync_user_creation(self, mock_extract, mock_query, mock_session):
        """Test that POST /sync creates a new user if not found"""
        
        mock_extract.return_value = {
            'sub': 'new-user-id',
            'preferred_username': 'NewUser',
            'email': 'new@test.com',
            'realm_access': {'roles': ['admin']} 
        }

        mock_query.filter_by.return_value.first.return_value = None

        response = self.client.post('/sync', headers={'Authorization': 'Bearer token'})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(mock_session.add.called)
        self.assertTrue(mock_session.commit.called)

if __name__ == '__main__':
    unittest.main()