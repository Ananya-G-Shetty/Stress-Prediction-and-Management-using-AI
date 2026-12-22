from flask_login import UserMixin
from bson.objectid import ObjectId
import bcrypt
from datetime import datetime

class User(UserMixin):
    def __init__(self, user_data):
        self.id = str(user_data['_id'])
        self.email = user_data['email']
        self.username = user_data['username']
        self.full_name = user_data.get('full_name', '')
        self.created_at = user_data.get('created_at', datetime.utcnow())
        self.avatar_color = user_data.get('avatar_color', '#8B4513')
    
    @staticmethod
    def get_by_id(user_id):
        from flask import current_app
        mongo = current_app.mongo
        user_data = mongo.db.users.find_one({'_id': ObjectId(user_id)})
        if user_data:
            return User(user_data)
        return None
    
    @staticmethod
    def get_by_email(email):
        from flask import current_app
        mongo = current_app.mongo
        user_data = mongo.db.users.find_one({'email': email.lower()})
        if user_data:
            return User(user_data)
        return None
    
    @staticmethod
    def create(email, username, password, full_name=''):
        from flask import current_app
        mongo = current_app.mongo
        import random
        
        # Hash password
        hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
        
        # Generate random avatar color
        colors = ['#8B4513', '#228B22', '#DAA520', '#CD853F', '#6B8E23', '#D2691E']
        avatar_color = random.choice(colors)
        
        user_data = {
            'email': email.lower(),
            'username': username,
            'password': hashed_password,
            'full_name': full_name,
            'avatar_color': avatar_color,
            'created_at': datetime.utcnow()
        }
        
        result = mongo.db.users.insert_one(user_data)
        user_data['_id'] = result.inserted_id
        return User(user_data)
    
    @staticmethod
    def verify_password(email, password):
        from flask import current_app
        mongo = current_app.mongo
        user_data = mongo.db.users.find_one({'email': email.lower()})
        if user_data:
            if bcrypt.checkpw(password.encode('utf-8'), user_data['password']):
                return User(user_data)
        return None
    
    def get_initials(self):
        if self.full_name:
            parts = self.full_name.split()
            if len(parts) >= 2:
                return (parts[0][0] + parts[1][0]).upper()
            return self.full_name[0].upper()
        return self.username[0].upper()