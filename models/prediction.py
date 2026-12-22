from bson.objectid import ObjectId
from datetime import datetime

class Prediction:
    def __init__(self, prediction_data):
        self.id = str(prediction_data['_id'])
        self.user_id = prediction_data['user_id']
        self.input_data = prediction_data['input_data']
        self.stress_level = prediction_data['stress_level']
        self.created_at = prediction_data.get('created_at', datetime.utcnow())
        self.recommendations_viewed = prediction_data.get('recommendations_viewed', False)
    
    @staticmethod
    def create(user_id, input_data, stress_level):
        from flask import current_app
        mongo = current_app.mongo
        
        prediction_data = {
            'user_id': user_id,
            'input_data': input_data,
            'stress_level': stress_level,
            'created_at': datetime.utcnow(),
            'recommendations_viewed': False
        }
        
        result = mongo.db.predictions.insert_one(prediction_data)
        prediction_data['_id'] = result.inserted_id
        return Prediction(prediction_data)
    
    @staticmethod
    def get_by_id(prediction_id):
        from flask import current_app
        mongo = current_app.mongo
        prediction_data = mongo.db.predictions.find_one({'_id': ObjectId(prediction_id)})
        if prediction_data:
            return Prediction(prediction_data)
        return None
    
    @staticmethod
    def get_user_predictions(user_id, limit=50):
        from flask import current_app
        mongo = current_app.mongo
        predictions = mongo.db.predictions.find(
            {'user_id': user_id}
        ).sort('created_at', -1).limit(limit)
        return [Prediction(p) for p in predictions]
    
    @staticmethod
    def mark_recommendations_viewed(prediction_id):
        from flask import current_app
        mongo = current_app.mongo
        mongo.db.predictions.update_one(
            {'_id': ObjectId(prediction_id)},
            {'$set': {'recommendations_viewed': True}}
        )

    @staticmethod
    def delete_by_id(prediction_id, user_id):
        from flask import current_app
        mongo = current_app.mongo
        try:
            oid = ObjectId(prediction_id)
        except Exception:
            return False
        result = mongo.db.predictions.delete_one({'_id': oid, 'user_id': user_id})
        return result.deleted_count > 0

    @staticmethod
    def update_user_predicted_dosha(user_id, dosha_result):
        """
        Update predicted Dosha across the user's prediction records when Daily Stress Tracker logs change.
        Always updates `input_data.predicted_dosha`, `input_data.dosha_scores`, `input_data.dosha_reason`,
        and updates `input_data.dosha` for records using Auto/tracker-driven Dosha.
        """
        from flask import current_app
        mongo = current_app.mongo
        dosha_name = dosha_result['dosha']
        mongo.db.predictions.update_many(
            {'user_id': user_id},
            {'$set': {
                'input_data.predicted_dosha': dosha_name,
                'input_data.dosha_scores': dosha_result['scores'],
                'input_data.dosha_reason': dosha_result['reason'],
                'input_data.dosha_source': dosha_result['source'],
            }}
        )
        mongo.db.predictions.update_many(
            {
                'user_id': user_id,
                '$or': [
                    {'input_data.dosha': {'$in': ['Auto', '', None]}},
                    {'input_data.dosha_auto': True},
                    {'input_data.dosha': {'$exists': False}},
                ]
            },
            {'$set': {
                'input_data.dosha': dosha_name,
                'input_data.dosha_auto': True,
            }}
        )
    
    @staticmethod
    def get_user_stats(user_id):
        from flask import current_app
        mongo = current_app.mongo
        
        pipeline = [
            {'$match': {'user_id': user_id}},
            {'$group': {
                '_id': '$stress_level',
                'count': {'$sum': 1}
            }}
        ]
        
        results = list(mongo.db.predictions.aggregate(pipeline))
        stats = {r['_id']: r['count'] for r in results}
        
        total = sum(stats.values())
        return {
            'total': total,
            'low': stats.get('Low', 0),
            'medium': stats.get('Medium', 0),
            'high': stats.get('High', 0)
        }