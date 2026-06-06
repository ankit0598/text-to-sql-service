from app.clients.azure_openai_client import AzureOpenAIClient
from app.prompts.prompt_builder import build_sql_generation_prompt
from app.utils.sql_cleaner import clean_sql_response

from app.utils.sql_parser import SQLParser
from app.validators.sql_type_detector import SQLTypeDetector
from app.validators.risk_assessor import RiskAssessor

from app.retrievers.hybrid_schema_retriever import HybridSchemaRetriever

class SQLGenerationService:
    def __init__(self):
        self.azure_client = AzureOpenAIClient()
        self.schema_retriever = HybridSchemaRetriever()
    def generate_sql(self, user_question:str):
       
        retrieved_documents = (
            self.schema_retriever.retrieve(
                database_name=user_question.database,
                question=user_question.question
            )
        )
        schema_context = "\n\n".join(retrieved_documents)

        print(schema_context)

        
        prompt = build_sql_generation_prompt(user_question=user_question,
                                             schema_context=schema_context)
        print("\n prompt sent to model\n")
        print(prompt)

        raw_sql = self.azure_client.generate_completion(prompt)
                
        cleaned_sql = clean_sql_response(raw_sql)

        is_valid = SQLParser.is_valid_sql(cleaned_sql)

        sql_type = SQLTypeDetector.detect(cleaned_sql)

        risk_level = RiskAssessor.assess(sql_type)

        if is_valid:
            tables_used = SQLParser.extract_tables(cleaned_sql)
            columns_used = SQLParser.extract_columns(cleaned_sql)
        else :
            tables_used = []
            columns_used = []
        
        return {
            "sql" : cleaned_sql,
            "sql_type": sql_type,
            "risk_level": risk_level,
            "tables_used": tables_used,
            "columns_used": columns_used,
            "is_valid": is_valid
        }
