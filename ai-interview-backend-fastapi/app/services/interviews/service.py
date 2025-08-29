from datetime import datetime
from fastapi import UploadFile
from motor.motor_asyncio import AsyncIOMotorDatabase
from bson import ObjectId  # <-- NOUVEL IMPORT
from app.clients import cv_agent_api
from app.models.mongo.cv_model import CVModel
from app.models.mongo.interview_history_model import InterviewHistoryModel
from app.models.mongo.feedback_model import FeedbackModel
from app.schemas.interview_schemas import InterviewMessage

# NOUVELLE FONCTION UTILITAIRE
def convert_objectid_to_str(data):
    """
    Parcourt récursivement un dictionnaire ou une liste pour convertir
    les ObjectId en chaînes de caractères.
    """
    if isinstance(data, dict):
        return {k: convert_objectid_to_str(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [convert_objectid_to_str(i) for i in data]
    elif isinstance(data, ObjectId):
        return str(data)
    else:
        return data

async def process_cv_upload(db: AsyncIOMotorDatabase, cv_file: UploadFile, user_id: str):
    parsed_data_raw = await cv_agent_api.parse_cv(cv_file)
    
    # CORRECTION : On nettoie les données dès leur réception
    parsed_data = convert_objectid_to_str(parsed_data_raw)
    
    cv_entry = CVModel(
        user_id=user_id,
        parsed_data=parsed_data,
        raw_text=None,
        upload_date=datetime.utcnow().isoformat()
    )
    cv_id = await CVModel.create(db, CVModel.collection_name, cv_entry.model_dump())
    
    # On renvoie les données nettoyées
    return cv_id, parsed_data

# ... Le reste du fichier ne change pas ...
async def start_interview_simulation(db: AsyncIOMotorDatabase, cv_id: str, initial_prompt: str, user_id: str):
    agent_response_raw = await cv_agent_api.simulate_interview(initial_prompt)
    agent_response = convert_objectid_to_str(agent_response_raw) # Par précaution

    conversation = [
        InterviewMessage(role="user", content=initial_prompt).model_dump(),
        InterviewMessage(role="agent", content=agent_response.get("response")).model_dump()
    ]
    interview_entry = InterviewHistoryModel(
        user_id=user_id,
        cv_id=cv_id,
        conversation=conversation,
        start_time=datetime.utcnow().isoformat()
    )
    interview_id = await InterviewHistoryModel.create(db, InterviewHistoryModel.collection_name, interview_entry.model_dump())
    return interview_id, conversation, agent_response.get("response")

async def continue_interview_simulation(db: AsyncIOMotorDatabase, interview_id: str, user_message: str):
    interview_history = await InterviewHistoryModel.get(db, InterviewHistoryModel.collection_name, {"_id": interview_id})
    if not interview_history:
        raise ValueError("Interview not found")

    current_conversation = interview_history.get("conversation", [])
    current_conversation.append(InterviewMessage(role="user", content=user_message).model_dump())

    full_prompt = "\n".join([msg["content"] for msg in current_conversation])
    agent_response_raw = await cv_agent_api.simulate_interview(full_prompt)
    agent_response = convert_objectid_to_str(agent_response_raw) # Par précaution

    current_conversation.append(InterviewMessage(role="agent", content=agent_response.get("response")).model_dump())

    await InterviewHistoryModel.update(db, InterviewHistoryModel.collection_name, 
                                       {"_id": interview_id}, 
                                       {"conversation": current_conversation})
    
    return current_conversation, agent_response.get("response")

async def submit_feedback(db: AsyncIOMotorDatabase, interview_id: str, feedback_content: dict, user_id: str):
    feedback_entry = FeedbackModel(
        user_id=user_id,
        interview_id=interview_id,
        feedback_content=feedback_content,
        feedback_date=datetime.utcnow().isoformat()
    )
    feedback_id = await FeedbackModel.create(db, FeedbackModel.collection_name, feedback_entry.model_dump())
    return feedback_id