import SplashModule
import sys
import os
import time
import threading
import subprocess
import json
from datetime import datetime, timedelta
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QLabel, QComboBox, QSpinBox,
                             QPushButton, QSystemTrayIcon, QMenu, QAction,
                             QMessageBox, QFrame, QDialog, QDialogButtonBox,
                             QFileDialog, QCheckBox)
from PyQt5.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, pyqtProperty, QPoint
from PyQt5.QtGui import QIcon, QFont, QPainter, QColor, QBrush, QPalette
import ctypes
from ctypes import wintypes

# 获取系统空闲时间的WinAPI函数
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ('cbSize', ctypes.c_uint),
        ('dwTime', ctypes.c_uint),
    ]


def get_idle_duration():
    """获取系统空闲时间（毫秒）"""
    lastInputInfo = LASTINPUTINFO()
    lastInputInfo.cbSize = ctypes.sizeof(lastInputInfo)
    user32.GetLastInputInfo(ctypes.byref(lastInputInfo))
    millis = kernel32.GetTickCount() - lastInputInfo.dwTime
    return millis


class TransparentWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(100, 100)

        # 设置半透明效果
        self.setWindowOpacity(0.7)

        # 创建布局
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)

        # 创建显示时间的标签
        self.time_label = QLabel("00:00")
        self.time_label.setAlignment(Qt.AlignCenter)
        self.time_label.setStyleSheet("""
            QLabel {
                background-color: rgba(50, 50, 50, 180);
                color: white;
                border-radius: 50px;
                font-size: 18px;
                font-weight: bold;
            }
        """)
        self.time_label.setFixedSize(100, 100)

        layout.addWidget(self.time_label)
        self.setLayout(layout)

        # 鼠标跟踪
        self.setMouseTracking(True)
        self.time_label.setMouseTracking(True)

        # 动画效果
        self.opacity_animation = QPropertyAnimation(self, b"windowOpacity")
        self.opacity_animation.setDuration(300)

        # 拖动相关变量
        self.dragging = False
        self.drag_position = QPoint()

        # 默认位置在右上角
        screen_geometry = QApplication.desktop().availableGeometry()
        self.move(screen_geometry.width() - self.width() - 20, 20)

    def update_time(self, minutes, seconds):
        self.time_label.setText(f"{minutes:02d}:{seconds:02d}")

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            # 开始拖动
            self.dragging = True
            self.drag_position = event.globalPos() - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.RightButton:
            # 右键点击显示菜单
            self.parent().show_context_menu(event.globalPos())

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton and self.dragging:
            # 拖动窗口
            self.move(event.globalPos() - self.drag_position)
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            # 停止拖动
            self.dragging = False
            event.accept()

    def enterEvent(self, event):
        # 鼠标进入时增加不透明度
        self.opacity_animation.setStartValue(self.windowOpacity())
        self.opacity_animation.setEndValue(0.9)
        self.opacity_animation.start()

    def leaveEvent(self, event):
        # 鼠标离开时恢复半透明
        self.opacity_animation.setStartValue(self.windowOpacity())
        self.opacity_animation.setEndValue(0.7)
        self.opacity_animation.start()


class ImportDialog(QDialog):
    def __init__(self, config_data, parent=None):
        super().__init__(parent)
        self.setWindowTitle("导入操作配置文件")
        self.setFixedSize(400, 250)

        layout = QVBoxLayout()

        # 标题
        title_label = QLabel("是否应用此操作配置文件？")
        title_label.setStyleSheet("font-size: 16px; font-weight: bold;")
        layout.addWidget(title_label)

        # 配置信息显示
        info_frame = QFrame()
        info_frame.setFrameStyle(QFrame.Box)
        info_frame.setStyleSheet("background-color: #f0f0f0; padding: 10px;")
        info_layout = QVBoxLayout()

        self.operation_label = QLabel(f"操作类型: {config_data.get('operation', '未知')}")
        self.time_label = QLabel(f"空闲时间: {config_data.get('minutes', 0)} 分钟")
        self.description_label = QLabel(f"描述: {config_data.get('description', '无')}")

        info_layout.addWidget(self.operation_label)
        info_layout.addWidget(self.time_label)
        info_layout.addWidget(self.description_label)

        info_frame.setLayout(info_layout)
        layout.addWidget(info_frame)

        # 立即开始选项
        self.auto_start_check = QCheckBox("导入后立即开始监控")
        self.auto_start_check.setChecked(True)
        layout.addWidget(self.auto_start_check)

        # 按钮
        button_layout = QHBoxLayout()
        self.apply_button = QPushButton("应用配置")
        self.cancel_button = QPushButton("取消")
        button_layout.addWidget(self.apply_button)
        button_layout.addWidget(self.cancel_button)
        layout.addLayout(button_layout)

        self.setLayout(layout)

        # 连接信号
        self.apply_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)


class TimerDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置空闲操作")
        self.setFixedSize(350, 250)

        layout = QVBoxLayout()

        # 操作类型选择
        operation_layout = QHBoxLayout()
        operation_layout.addWidget(QLabel("操作类型:"))
        self.operation_combo = QComboBox()
        self.operation_combo.addItems(["关机", "睡眠", "重启"])
        operation_layout.addWidget(self.operation_combo)
        operation_layout.addStretch()
        layout.addLayout(operation_layout)

        # 空闲时间设置
        time_layout = QHBoxLayout()
        time_layout.addWidget(QLabel("空闲时间:"))

        self.minutes_spin = QSpinBox()
        self.minutes_spin.setRange(1, 480)  # 最多8小时
        self.minutes_spin.setSuffix(" 分钟")
        self.minutes_spin.setValue(10)  # 默认10分钟
        time_layout.addWidget(self.minutes_spin)

        layout.addLayout(time_layout)

        # 配置文件选项
        config_layout = QHBoxLayout()
        self.save_config_check = QCheckBox("保存为配置文件")
        config_layout.addWidget(self.save_config_check)

        self.config_name_edit = QLineEdit()
        self.config_name_edit.setPlaceholderText("配置文件名称（可选）")
        self.config_name_edit.setEnabled(False)
        config_layout.addWidget(self.config_name_edit)

        layout.addLayout(config_layout)

        # 说明文字
        info_label = QLabel("注意: 系统将在设定的空闲时间后执行操作\n如果有任何操作，计时器将重置")
        info_label.setStyleSheet("color: gray; font-size: 10px;")
        layout.addWidget(info_label)

        # 按钮
        button_layout = QHBoxLayout()
        self.start_button = QPushButton("开始监控")
        self.cancel_button = QPushButton("取消")
        button_layout.addWidget(self.start_button)
        button_layout.addWidget(self.cancel_button)
        layout.addLayout(button_layout)

        self.setLayout(layout)

        # 连接信号
        self.start_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self.save_config_check.toggled.connect(self.config_name_edit.setEnabled)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("电脑空闲操作管理器")
        self.setFixedSize(450, 350)

        # 初始化变量
        self.idle_timer = None
        self.idle_threshold = 0  # 空闲阈值（毫秒）
        self.current_operation = None
        self.is_monitoring = False

        # 创建系统托盘图标
        self.create_tray_icon()

        # 创建透明悬浮组件
        self.transparent_widget = TransparentWidget(self)

        # 创建UI
        self.init_ui()

        # 创建定时器用于检测空闲时间和更新显示
        self.idle_check_timer = QTimer()
        self.idle_check_timer.timeout.connect(self.check_idle_time)
        self.idle_check_timer.start(1000)  # 每秒检测一次

        # 检查命令行参数
        self.check_command_line_args()

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        layout = QVBoxLayout()

        # 标题
        title_label = QLabel("电脑空闲操作管理器")
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet("font-size: 18px; font-weight: bold; margin: 10px;")
        layout.addWidget(title_label)

        # 当前状态
        self.status_label = QLabel("当前状态: 未开启空闲监控")
        self.status_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status_label)

        # 剩余时间
        self.remaining_label = QLabel("剩余时间: --:--")
        self.remaining_label.setAlignment(Qt.AlignCenter)
        self.remaining_label.setStyleSheet("font-size: 24px; font-weight: bold; color: #2E8B57;")
        layout.addWidget(self.remaining_label)

        # 按钮区域
        button_layout = QVBoxLayout()

        # 快速操作按钮
        quick_buttons_layout = QHBoxLayout()
        self.shutdown_btn = QPushButton("立即关机")
        self.sleep_btn = QPushButton("立即睡眠")
        self.restart_btn = QPushButton("立即重启")

        quick_buttons_layout.addWidget(self.shutdown_btn)
        quick_buttons_layout.addWidget(self.sleep_btn)
        quick_buttons_layout.addWidget(self.restart_btn)

        button_layout.addLayout(quick_buttons_layout)

        # 空闲监控按钮
        timer_buttons_layout = QHBoxLayout()
        self.set_timer_btn = QPushButton("设置空闲监控")
        self.cancel_timer_btn = QPushButton("取消空闲监控")

        timer_buttons_layout.addWidget(self.set_timer_btn)
        timer_buttons_layout.addWidget(self.cancel_timer_btn)

        button_layout.addLayout(timer_buttons_layout)

        # 配置文件按钮
        config_buttons_layout = QHBoxLayout()
        self.export_config_btn = QPushButton("导出配置")
        self.import_config_btn = QPushButton("导入配置")

        config_buttons_layout.addWidget(self.export_config_btn)
        config_buttons_layout.addWidget(self.import_config_btn)

        button_layout.addLayout(config_buttons_layout)

        layout.addLayout(button_layout)

        # 最小化到托盘按钮
        self.minimize_btn = QPushButton("最小化到托盘")
        layout.addWidget(self.minimize_btn)

        central_widget.setLayout(layout)

        # 连接信号
        self.shutdown_btn.clicked.connect(lambda: self.execute_operation("shutdown"))
        self.sleep_btn.clicked.connect(lambda: self.execute_operation("sleep"))
        self.restart_btn.clicked.connect(lambda: self.execute_operation("restart"))
        self.set_timer_btn.clicked.connect(self.show_timer_dialog)
        self.cancel_timer_btn.clicked.connect(self.cancel_monitoring)
        self.minimize_btn.clicked.connect(self.hide_to_tray)
        self.export_config_btn.clicked.connect(self.export_config)
        self.import_config_btn.clicked.connect(self.import_config)

    def create_tray_icon(self):
        # 创建系统托盘图标
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(self.style().standardIcon(self.style().SP_ComputerIcon))

        # 创建托盘菜单
        tray_menu = QMenu()

        show_action = QAction("显示主窗口", self)
        show_action.triggered.connect(self.show_main_window)
        tray_menu.addAction(show_action)

        set_timer_action = QAction("设置空闲监控", self)
        set_timer_action.triggered.connect(self.show_timer_dialog)
        tray_menu.addAction(set_timer_action)

        tray_menu.addSeparator()

        export_action = QAction("导出配置", self)
        export_action.triggered.connect(self.export_config)
        tray_menu.addAction(export_action)

        import_action = QAction("导入配置", self)
        import_action.triggered.connect(self.import_config)
        tray_menu.addAction(import_action)

        tray_menu.addSeparator()

        shutdown_action = QAction("立即关机", self)
        shutdown_action.triggered.connect(lambda: self.execute_operation("shutdown"))
        tray_menu.addAction(shutdown_action)

        sleep_action = QAction("立即睡眠", self)
        sleep_action.triggered.connect(lambda: self.execute_operation("sleep"))
        tray_menu.addAction(sleep_action)

        restart_action = QAction("立即重启", self)
        restart_action.triggered.connect(lambda: self.execute_operation("restart"))
        tray_menu.addAction(restart_action)

        tray_menu.addSeparator()

        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.quit_application)
        tray_menu.addAction(quit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self.tray_icon_activated)
        self.tray_icon.show()

    def tray_icon_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.show_main_window()

    def show_main_window(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def hide_to_tray(self):
        self.hide()
        self.transparent_widget.show()

    def show_context_menu(self, pos):
        # 创建右键菜单
        menu = QMenu()

        show_action = QAction("显示主窗口", self)
        show_action.triggered.connect(self.show_main_window)
        menu.addAction(show_action)

        set_timer_action = QAction("设置空闲监控", self)
        set_timer_action.triggered.connect(self.show_timer_dialog)
        menu.addAction(set_timer_action)

        menu.addSeparator()

        export_action = QAction("导出配置", self)
        export_action.triggered.connect(self.export_config)
        menu.addAction(export_action)

        import_action = QAction("导入配置", self)
        import_action.triggered.connect(self.import_config)
        menu.addAction(import_action)

        menu.addSeparator()

        if self.is_monitoring:
            cancel_action = QAction("取消空闲监控", self)
            cancel_action.triggered.connect(self.cancel_monitoring)
            menu.addAction(cancel_action)
            menu.addSeparator()

        shutdown_action = QAction("立即关机", self)
        shutdown_action.triggered.connect(lambda: self.execute_operation("shutdown"))
        menu.addAction(shutdown_action)

        sleep_action = QAction("立即睡眠", self)
        sleep_action.triggered.connect(lambda: self.execute_operation("sleep"))
        menu.addAction(sleep_action)

        restart_action = QAction("立即重启", self)
        restart_action.triggered.connect(lambda: self.execute_operation("restart"))
        menu.addAction(restart_action)

        menu.addSeparator()

        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self.quit_application)
        menu.addAction(quit_action)

        menu.exec_(pos)

    def show_timer_dialog(self):
        dialog = TimerDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            minutes = dialog.minutes_spin.value()
            operation = dialog.operation_combo.currentText()

            # 保存配置文件
            if dialog.save_config_check.isChecked():
                config_name = dialog.config_name_edit.text().strip()
                if not config_name:
                    config_name = f"{operation}_{minutes}分钟"
                self.save_config(minutes, operation, config_name)

            self.start_monitoring(minutes, operation)

    def start_monitoring(self, minutes, operation):
        # 设置监控参数
        self.idle_threshold = minutes * 60 * 1000  # 转换为毫秒
        self.current_operation = operation
        self.is_monitoring = True

        # 更新状态
        self.status_label.setText(f"当前状态: 监控空闲{minutes}分钟后{operation}")

        # 显示悬浮组件
        self.transparent_widget.show()

        QMessageBox.information(self, "监控设置成功",
                                f"已设置空闲{minutes}分钟后执行{operation}操作\n如果有操作，计时器将重置")

    def cancel_monitoring(self):
        self.is_monitoring = False
        self.idle_threshold = 0
        self.current_operation = None

        self.status_label.setText("当前状态: 未开启空闲监控")
        self.remaining_label.setText("剩余时间: --:--")
        self.transparent_widget.update_time(0, 0)

        QMessageBox.information(self, "取消成功", "已取消空闲监控")

    def check_idle_time(self):
        if self.is_monitoring:
            idle_time = get_idle_duration()  # 获取系统空闲时间（毫秒）

            if idle_time >= self.idle_threshold:
                # 空闲时间超过阈值，执行操作
                self.execute_operation(self.current_operation)
            else:
                # 更新剩余时间显示
                remaining_ms = self.idle_threshold - idle_time
                remaining_seconds = remaining_ms // 1000
                minutes = remaining_seconds // 60
                seconds = remaining_seconds % 60

                self.remaining_label.setText(f"剩余时间: {minutes:02d}:{seconds:02d}")
                self.transparent_widget.update_time(minutes, seconds)
        else:
            # 未在监控状态
            self.remaining_label.setText("剩余时间: --:--")
            self.transparent_widget.update_time(0, 0)

    def execute_operation(self, operation):
        operation_map = {
            "关机": "shutdown",
            "睡眠": "sleep",
            "重启": "restart"
        }

        # 如果传入的是中文，转换为英文
        if operation in operation_map:
            operation = operation_map[operation]

        try:
            if operation == "shutdown":
                # 关机命令
                if os.name == 'nt':  # Windows
                    os.system("shutdown /s /t 0")
                else:  # Linux/Mac
                    os.system("shutdown -h now")

            elif operation == "restart":
                # 重启命令
                if os.name == 'nt':  # Windows
                    os.system("shutdown /r /t 0")
                else:  # Linux/Mac
                    os.system("reboot")

            elif operation == "sleep":
                # 睡眠命令
                if os.name == 'nt':  # Windows
                    os.system("rundll32.exe powrprof.dll,SetSuspendState 0,1,0")
                else:  # Linux/Mac
                    os.system("systemctl suspend")  # 对于使用systemd的Linux系统

        except Exception as e:
            QMessageBox.critical(self, "错误", f"执行操作时出错: {str(e)}")

    def export_config(self):
        """导出配置为.aodsdata文件"""
        if not self.is_monitoring:
            QMessageBox.warning(self, "警告", "当前没有活动的监控设置，无法导出配置")
            return

        # 获取保存文件路径
        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出配置",
            f"{self.current_operation}_{self.idle_threshold // 60000}分钟.aodsdata",
            "自动操作检测系统文件 (*.aodsdata)"
        )

        if file_path:
            # 确保文件扩展名正确
            if not file_path.endswith('.aodsdata'):
                file_path += '.aodsdata'

            # 创建配置数据
            config_data = {
                "minutes": self.idle_threshold // 60000,  # 转换回分钟
                "operation": self.current_operation,
                "description": f"空闲{self.idle_threshold // 60000}分钟后{self.current_operation}",
                "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "version": "1.0"
            }

            # 保存到文件
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(config_data, f, ensure_ascii=False, indent=2)
                QMessageBox.information(self, "成功", f"配置已导出到: {file_path}")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"导出配置失败: {str(e)}")

    def import_config(self):
        """导入.aodsdata配置文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "导入配置", "", "自动操作检测系统文件 (*.aodsdata)"
        )

        if file_path:
            self.load_config_file(file_path)

    def load_config_file(self, file_path):
        """加载并应用配置文件"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                config_data = json.load(f)

            # 验证配置文件格式
            if "minutes" not in config_data or "operation" not in config_data:
                QMessageBox.warning(self, "错误", "配置文件格式不正确")
                return

            # 显示导入对话框
            dialog = ImportDialog(config_data, self)
            if dialog.exec_() == QDialog.Accepted:
                minutes = config_data["minutes"]
                operation = config_data["operation"]

                # 应用配置
                if dialog.auto_start_check.isChecked():
                    self.start_monitoring(minutes, operation)
                else:
                    # 只设置但不启动
                    self.idle_threshold = minutes * 60 * 1000
                    self.current_operation = operation
                    self.is_monitoring = False
                    self.status_label.setText(f"配置已加载: 空闲{minutes}分钟后{operation} (未启动)")

        except Exception as e:
            QMessageBox.critical(self, "错误", f"导入配置失败: {str(e)}")

    def save_config(self, minutes, operation, name):
        """保存配置到文件"""
        # 创建配置目录
        config_dir = os.path.join(os.path.expanduser("~"), "AODS_Configs")
        if not os.path.exists(config_dir):
            os.makedirs(config_dir)

        # 创建配置文件路径
        file_path = os.path.join(config_dir, f"{name}.aodsdata")

        # 创建配置数据
        config_data = {
            "minutes": minutes,
            "operation": operation,
            "description": f"空闲{minutes}分钟后{operation}",
            "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "version": "1.0"
        }

        # 保存到文件
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(config_data, f, ensure_ascii=False, indent=2)
            QMessageBox.information(self, "成功", f"配置已保存到: {file_path}")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"保存配置失败: {str(e)}")

    def check_command_line_args(self):
        """检查命令行参数，处理文件关联"""
        if len(sys.argv) > 1:
            file_path = sys.argv[1]
            if file_path.endswith('.aodsdata'):
                self.load_config_file(file_path)

    def quit_application(self):
        # 退出应用
        QApplication.quit()

    def closeEvent(self, event):
        # 重写关闭事件，使其最小化到托盘
        event.ignore()
        self.hide_to_tray()


# 添加缺少的QLineEdit导入
from PyQt5.QtWidgets import QLineEdit

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    window = MainWindow()
    window.show()

    sys.exit(app.exec_())