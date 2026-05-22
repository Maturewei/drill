import sqlite3

class CameraBoxTable:
    def __init__(self, ip, PowerHead, Drill):
        self.Ip = ip
        self.PowerHeadBox = PowerHead
        self.DrillBox = Drill

    def __repr__(self):
        return (f"CameraBoxData(ip={self.Ip}, PowerHead={self.PowerHeadBox}, "
                f"Drill={self.DrillBox})")

class CameraBoxManager:
    def __init__(self, db_name='databasefiles/tuizuan.db'):
        self.db_name = db_name
        self.create_table()

    def create_table(self):
        """创建摄像机表（如果不存在）。"""
        create_table_sql = '''
            CREATE TABLE IF NOT EXISTS CameraBox (
                                IP TEXT PRIMARY KEY,
                                PowerHead TEXT NOT NULL,
                                Drill TEXT NOT NULL
                            )
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(create_table_sql)
            conn.commit()

    def insert_or_update_camera(self, CameraBox: CameraBoxTable):
        insert_sql = '''
            INSERT INTO CameraBox (IP, PowerHead, Drill)
            VALUES (?, ?, ?)
            ON CONFLICT (IP) DO UPDATE SET
                PowerHead = excluded.PowerHead,
                Drill = excluded.Drill
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(insert_sql, (
                CameraBox.Ip,
                CameraBox.PowerHeadBox,
                CameraBox.DrillBox,
            ))
            conn.commit()

    def update_camera(self, ip, **kwargs):
        """更新指定 IP 的摄像机记录。"""
        update_sql = 'UPDATE CameraBox SET '
        update_fields = []
        values = []

        for key, value in kwargs.items():
            update_fields.append(f"{key} = ?")
            values.append(value)

        update_sql += ', '.join(update_fields) + ' WHERE IP = ?'
        values.append(ip)

        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(update_sql, values)
            conn.commit()

    def delete_camera(self, ip):
        """删除指定 IP 的摄像机记录。"""
        delete_sql = 'DELETE FROM CameraBox WHERE IP = ?'
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(delete_sql, (ip,))
            conn.commit()

        if cursor.rowcount == 0:
            raise ValueError(f"{ip} does not exist and deleted failed")

    def query_cameras(self):
        """查询所有摄像机记录。"""
        query_sql = 'SELECT * FROM CameraBox'
        cameras = []
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(query_sql)
            results = cursor.fetchall()
            for row in results:
                cameras.append(CameraBoxTable(*row))  # 将行解包为 CameraTable 实例
        return cameras

    def query_camera_by_ip(self, ip):
        """根据 IP 查询摄像机记录。"""
        query_sql = 'SELECT * FROM CameraBox WHERE IP = ?'
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(query_sql, (ip,))
            result = cursor.fetchone()  # 获取查询结果
            if result:
                return CameraBoxTable(*result)  # 如果存在，返回 CameraTable 实例
            else:
                return None