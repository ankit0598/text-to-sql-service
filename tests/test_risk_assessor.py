from app.validators.risk_assessor import RiskAssessor

test_cases = [
    "SELECT",
    "INSERT",
    "UPDATE",
    "DELETE",
    "CREATE_TABLE",
    "ALTER_TABLE",
    "DROP_TABLE"
]

for sql_type in test_cases : 
    risk = RiskAssessor.assess(sql_type)

    print(f"{sql_type} -> {risk}")