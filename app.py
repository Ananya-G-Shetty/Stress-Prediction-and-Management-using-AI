from flask import Flask
from flask_pymongo import PyMongo
from flask_login import LoginManager
from config import Config
import os

mongo = PyMongo()
login_manager = LoginManager()

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    
    # Initialize extensions
    mongo.init_app(app)
    app.mongo = mongo
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Please log in to access this page.'
    login_manager.login_message_category = 'info'
    
    # User loader
    from models.user import User
    
    @login_manager.user_loader
    def load_user(user_id):
        return User.get_by_id(user_id)
    
    # Register blueprints
    from routes.auth import auth_bp
    from routes.main import main_bp
    from routes.prediction import prediction_bp
    from routes.weekly import weekly_bp
    from models.weekly_cycle import WeeklyCycleStore
    
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(prediction_bp)
    app.register_blueprint(weekly_bp)
    
    # Create indexes gracefully so DB connectivity issues report clearly
    with app.app_context():
        try:
            mongo.db.users.create_index('email', unique=True)
            mongo.db.predictions.create_index('user_id')
            mongo.db.predictions.create_index('created_at')
            WeeklyCycleStore.ensure_indexes(mongo)
        except Exception as exc:
            print(f"[Warning] Could not initialize MongoDB indexes: {exc}")
            print("Check that MONGO_URI is valid and your IP is allowed in MongoDB Atlas Network Access.")
    
    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=app.config.get('FLASK_DEBUG', False), port=5000)