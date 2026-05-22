# -*- coding: utf-8 -*-
# @Author  : Supine
# @Time    : 2024/10/10 18:03
# @Function:
import sqlite3

class ColorconfigTable:
    def __init__(self, id, is_people_color, people_color, is_drill_pipe_color, drill_pipe_color,
                 is_power_device_color, power_device_color, is_label, label_color):
        self.Id = id
        self.IsPeopleColor = is_people_color
        self.PeopleColor = people_color
        self.IsDrillPipeColor = is_drill_pipe_color
        self.DrillPipeColor = drill_pipe_color
        self.IsPowerDeviceColor = is_power_device_color
        self.PowerDeviceColor = power_device_color
        self.IsLabel = is_label
        self.LabelColor = label_color

    def __repr__(self):
        return (f"ColorSettings(id={self.Id}, is_people_color={self.IsPeopleColor}, "
                f"people_color='{self.PeopleColor}', is_drill_pipe_color={self.IsDrillPipeColor}, "
                f"drill_pipe_color='{self.DrillPipeColor}', is_power_device_color={self.IsPowerDeviceColor}, "
                f"power_device_color='{self.PowerDeviceColor}', is_label={self.IsLabel}, "
                f"label_color='{self.LabelColor}')")


class ColorconfigManager:
    def __init__(self, db_name='databasefiles/tuizuan.db'):
        self.db_name = db_name
        self.create_table()

    def create_table(self):
        """创建颜色设置表（如果不存在）。"""
        create_table_sql = '''
            CREATE TABLE IF NOT EXISTS color_config (
                id INTEGER PRIMARY KEY,
                is_people_color INTEGER,
                people_color TEXT,
                is_drill_pipe_color INTEGER,
                drill_pipe_color TEXT,
                is_power_device_color INTEGER,
                power_device_color TEXT,
                is_label INTEGER,
                label_color TEXT
            )
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(create_table_sql)
            conn.commit()

    def insert_color_setting(self, color_setting: ColorconfigTable):
        """插入新的颜色设置记录。"""
        insert_sql = '''
            INSERT INTO color_config (id, is_people_color, people_color, is_drill_pipe_color,
                                        drill_pipe_color, is_power_device_color, power_device_color,
                                        is_label, label_color)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(insert_sql, (
                color_setting.id,
                color_setting.is_people_color,
                color_setting.people_color,
                color_setting.is_drill_pipe_color,
                color_setting.drill_pipe_color,
                color_setting.is_power_device_color,
                color_setting.power_device_color,
                color_setting.is_label,
                color_setting.label_color
            ))
            conn.commit()

    def update_color_setting(self, id, **kwargs):
        """更新指定 ID 的颜色设置记录。"""
        update_sql = 'UPDATE color_config SET '
        update_fields = []
        values = []

        for key, value in kwargs.items():
            update_fields.append(f"{key} = ?")
            values.append(value)

        update_sql += ', '.join(update_fields) + ' WHERE id = ?'
        values.append(id)

        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(update_sql, values)
            conn.commit()

    def delete_color_setting(self, id):
        """删除指定 ID 的颜色设置记录。"""
        delete_sql = 'DELETE FROM color_config WHERE id = ?'
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(delete_sql, (id,))
            conn.commit()

    def query_color_settings(self):
        """查询所有颜色设置记录。"""
        query_sql = 'SELECT * FROM color_config'
        color_settings_list = []
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(query_sql)
            results = cursor.fetchall()
            for row in results:
                color_settings_list.append(ColorconfigTable(*row))  # 将行解包为 ColorSettings 实例
        return color_settings_list

    def upsert_color_setting(self, color_setting: ColorconfigTable):
        """如果记录存在则更新，否则插入。"""
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()

            # 1. 检查记录是否存在
            check_sql = 'SELECT 1 FROM color_config WHERE id = ?'
            cursor.execute(check_sql, (color_setting.Id,))
            result = cursor.fetchone()

            if result:  # 如果记录存在，执行更新操作
                update_sql = '''
                    UPDATE color_config
                    SET is_people_color = ?, people_color = ?, 
                        is_drill_pipe_color = ?, drill_pipe_color = ?, 
                        is_power_device_color = ?, power_device_color = ?, 
                        is_label = ?, label_color = ?
                    WHERE id = ?
                '''
                cursor.execute(update_sql, (
                    color_setting.IsPeopleColor,
                    color_setting.PeopleColor,
                    color_setting.IsDrillPipeColor,
                    color_setting.DrillPipeColor,
                    color_setting.IsPowerDeviceColor,
                    color_setting.PowerDeviceColor,
                    color_setting.IsLabel,
                    color_setting.LabelColor,
                    color_setting.Id
                ))
            else:  # 如果记录不存在，执行插入操作
                insert_sql = '''
                    INSERT INTO color_config (id, is_people_color, people_color, is_drill_pipe_color,
                                                drill_pipe_color, is_power_device_color, power_device_color,
                                                is_label, label_color)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                '''
                cursor.execute(insert_sql, (
                    color_setting.Id,
                    color_setting.IsPeopleColor,
                    color_setting.PeopleColor,
                    color_setting.IsDrillPipeColor,
                    color_setting.DrillPipeColor,
                    color_setting.IsPowerDeviceColor,
                    color_setting.PowerDeviceColor,
                    color_setting.IsLabel,
                    color_setting.LabelColor
                ))
            conn.commit()