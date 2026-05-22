import sqlite3

class QueryHistoryDataTable:
    def __init__(self, ip, drill_code, start_time, end_time, total_count, credibility, repeat_flag, keep_time):
        self.ip = ip
        self.drill_code = drill_code
        self.start_time = start_time
        self.end_time = end_time
        self.total_count = total_count
        self.credibility = credibility
        self.repeat_flag = repeat_flag
        self.keep_time = keep_time

    def __repr__(self):
        return (f"DrillData(ip={self.ip}, drill_code={self.drill_code}, "
                f"start_time={self.start_time}, end_time={self.end_time}, "
                f"total_count={self.total_count}, credibility={self.credibility}, "
                f"repeat_flag={self.repeat_flag}, keep_time={self.keep_time})")


class QueryHistoryDataManager:
    def __init__(self, db_name='databasefiles/tuizuan.db'):
        """Initialize the DatabaseManager with a SQLite database."""
        self.db_name = db_name
        self.create_table()

    def create_table(self):
        """Create the table if it doesn't exist."""
        create_table_sql = '''
            CREATE TABLE IF NOT EXISTS QueryHistoryData (
                    IP TEXT,
                    DRILLCODE TEXT NOT NULL,
                    STARTTIME TEXT NOT NULL,
                    ENDTIME TEXT NOT NULL,
                    TOTALCOUNT TEXT NOT NULL,
                    CREDIBILITY TEXT NOT NULL,
                    REPEATFLAG TEXT NOT NULL,
                    KEEPTIME TEXT NOT NULL
                )
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(create_table_sql)
            conn.commit()

    def insert_record(self, record: QueryHistoryDataTable):
        """Insert a new record into the drill_data table."""
        insert_sql = '''
            INSERT INTO QueryHistoryData (IP, DRILLCODE, STARTTIME, ENDTIME, TOTALCOUNT, CREDIBILITY, REPEATFLAG, KEEPTIME)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(insert_sql, (
                record.ip,
                record.drill_code,
                record.start_time,
                record.end_time,
                record.total_count,
                record.credibility,
                record.repeat_flag,
                record.keep_time
            ))
            conn.commit()

    def query_records(self):
        """Query all records from the drill_data table."""
        query_sql = 'SELECT * FROM QueryHistoryData'
        records = []
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(query_sql)
            results = cursor.fetchall()
            for row in results:
                records.append(QueryHistoryDataTable(*row))  # Unpack row directly into DrillData
        return records

    def query_records_by_ip(self, ip):
        """Query records by IP address."""
        query_sql = 'SELECT * FROM QueryHistoryData WHERE IP = ?'
        records = []
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(query_sql, (ip,))
            results = cursor.fetchall()
            for row in results:
                records.append(QueryHistoryDataTable(*row))  # Unpack row directly into DrillData
        return records