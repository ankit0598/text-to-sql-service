import pyodbc

print(pyodbc.drivers())

conn = pyodbc.connect(
    "DRIVER={ODBC Driver 18 for SQL Server};"
    "SERVER=localhost;"
    "DATABASE=AI_SQL_ASSISTANT;"
    "Trusted_Connection=yes;"
    "Encrypt=no;"
    "TrustedServerCertificate=yes;"
)

cursor = conn.cursor()

cursor.execute("select name from sys.tables")

for row in cursor.fetchall() :
    print(row[0])



