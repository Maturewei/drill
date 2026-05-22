# -*- coding: utf-8 -*-
# @Author  : Supine
# @Time    : 2024/10/10 18:03
# @Function:
import sqlite3

class DrillTable:
    def __init__(self, ip, drill_code, inclination, azimuth, device_type, current_time, messege):
        self.Ip = ip
        self.DrillCode = drill_code
        self.Inclination = inclination
        self.Azimuth = azimuth
        self.DeviceType = device_type
        self.CurrentTime = current_time
        self.Messege = messege

    def __repr__(self):
        return (f"DrillData(ip={self.Ip}, drill_code={self.DrillCode}, inclination={self.Inclination}, "
                f"azimuth={self.Azimuth}, device_type={self.DeviceType}, current_time={self.CurrentTime}, "
                f"messege={self.Messege})")



class DrillManager:
    def __init__(self, ):
        self.db_name = 'databasefiles/tuizuan.db'
        self._create_table()

    def _create_table(self):
        create_table_sql = '''
            CREATE TABLE IF NOT EXISTS drill (
                IP TEXT PRIMARY KEY,
                DRILLCODE TEXT NOT NULL,
                INCLINATION FLOAT NOT NULL,
                AZIMUTH FLOAT NOT NULL,
                DEVICETYPE INT NOT NULL,
                CURRENTTIME TEXT NOT NULL,
                MESSEGE TEXT 
            )
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(create_table_sql)
            conn.commit()

    def insert_data(self, drill_data):
        insert_sql = '''
            INSERT INTO drill (IP, DRILLCODE, INCLINATION, AZIMUTH, DEVICETYPE, CURRENTTIME, MESSEGE)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(insert_sql, (drill_data.Ip, drill_data.DrillCode, drill_data.Inclination,
                                        drill_data.Azimuth, drill_data.DeviceType, drill_data.CurrentTime,
                                        drill_data.Messege))
            conn.commit()

    def upsert_data(self, drill_data):
        # 首先尝试查询该 IP 地址的数据
        existing_data = self.query_by_ip(drill_data.Ip)
        if existing_data:
            # 如果存在，则更新数据
            self.update_data(drill_data.Ip, drill_data)
        else:
            # 如果不存在，则插入新数据
            self.insert_data(drill_data)

    def update_data(self, ip, updated_data):
        update_sql = '''
            UPDATE drill
            SET DRILLCODE = ?, INCLINATION = ?, AZIMUTH = ?, DEVICETYPE = ?, CURRENTTIME = ?, MESSEGE = ?
            WHERE IP = ?
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(update_sql, (updated_data.DrillCode, updated_data.Inclination, updated_data.Azimuth,
                                        updated_data.DeviceType, updated_data.CurrentTime, updated_data.Messege, ip))
            conn.commit()

    def delete_data(self, ip):
        delete_sql = '''
            DELETE FROM drill WHERE IP = ?
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(delete_sql, (ip,))
            conn.commit()

    def fetch_all_data(self):
        fetch_sql = 'SELECT * FROM drill'
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(fetch_sql)
            results = cursor.fetchall()
            # 将每条记录转换为 DrillData 对象
            drill_data_list = []
            for row in results:
                drill_data = DrillTable(
                    ip=row[0],
                    drill_code=row[1],
                    inclination=row[2],
                    azimuth=row[3],
                    device_type=row[4],
                    current_time=row[5],
                    messege=row[6]
                )
                drill_data_list.append(drill_data)

            return drill_data_list

    def query_by_ip(self, ip):
        fetch_sql = 'SELECT * FROM drill WHERE IP = ?'
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(fetch_sql, (ip,))
            result = cursor.fetchone()
            if result:
                # 将查询结果转换为 DrillTable 对象
                _tempdrill = DrillTable(
                    ip=result[0],
                    drill_code=result[1],
                    inclination=result[2],
                    azimuth=result[3],
                    device_type=result[4],
                    current_time=result[5],
                    messege=result[6]
                )
                return _tempdrill
            else:
                return None