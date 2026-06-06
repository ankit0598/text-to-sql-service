from pydantic import BaseModel

class SQLGenerationRequest(BaseModel): 
    
    database: str
    question: str
