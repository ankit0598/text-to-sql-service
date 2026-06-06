from app.validators.sql_type_detector import SQLTypeDetector

test_queries = [
    "Select * from customers",
    "INSERT into customers(id,name) values(1,'Ankit')",
    "update customers set name='John' where id = 1",
    "drop table customers",
    "delete from customers where id=1"
]

for query in test_queries:
    sql_type = SQLTypeDetector.detect(query)

    print(f"Query:{query}")
    print(f"Type: {sql_type}")
    print("_" * 50)