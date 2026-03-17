from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit
import socket
import os

app = Flask(__name__)
# 密钥用于加密session等，随意设置
app.config['SECRET_KEY'] = 'secret_seed_key'
# 启用异步模式以支持实时通信
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

# 全局变量存储总销量 (如果重启程序，数据会归零；正式场合建议存入sqlite数据库)
total_sales = 0
# 记录提交历史，防止重复提交逻辑可在此扩展
sales_history = []


# 获取本机IP，用于生成二维码链接
def get_host_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
    finally:
        s.close()
    return ip

def get_dealers_list():
    file_path = 'dealers.txt'
    dealers = []
    # 判断文件是否存在
    if os.path.exists(file_path):
        try:
            # encoding='utf-8' 非常重要，防止中文乱码
            with open(file_path, 'r', encoding='utf-8') as f:
                for line in f:
                    name = line.strip()
                    if name: # 去除空行
                        dealers.append(name)
        except Exception as e:
            print(f"读取名单出错: {e}")
            return ["读取失败"]
    else:
        # 如果没有文件，给几个默认测试数据
        return ["测试经销商A", "测试经销商B (请创建dealers.txt)"]
    return dealers

@app.route('/')
def index():
    return "后台服务正在运行..."


# 手机端页面：输入采购量
@app.route('/input')
def mobile_input():
    # 获取名单
    dealer_list = get_dealers_list()
    # 传给前端
    return render_template('mobile.html', dealers=dealer_list)


# 大屏幕页面：显示数据
@app.route('/screen')
def screen_display():
    return render_template('screen.html', initial_total=total_sales)


# 接收手机提交的数据接口
@app.route('/submit_sales', methods=['POST'])
def submit_sales():
    global total_sales
    try:
        data = request.json
        amount = float(data.get('amount', 0))
        dealer_name = data.get('name', '未知经销商')

        if amount > 0:
            total_sales += amount
            sales_history.append({'name': dealer_name, 'amount': amount})

            # 核心步骤：向所有连接的大屏幕广播最新数据
            # 'update_data' 是前端监听的事件名
            socketio.emit('update_data', {'total': total_sales, 'latest': amount, 'dealer': dealer_name})

            return jsonify({'status': 'success', 'msg': '提交成功'})
        else:
            return jsonify({'status': 'error', 'msg': '数值必须大于0'})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)})


# ================= 新增：隐藏的后台控制面板 =================

# 设定你的管理员重置密码（例如：8888）
ADMIN_PASSWORD = "8888"


@app.route('/admin_control')
def admin_control():
    # 提供一个极简的HTML页面用于控制大屏
    return '''
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>大屏控制中心</title>
        <style>
            body { font-family: sans-serif; display: flex; flex-direction: column; align-items: center; margin-top: 50px; background-color: #f4f4f9; }
            h2 { color: #333; }
            p { color: #666; margin-bottom: 30px; }
            button { padding: 15px 30px; font-size: 18px; font-weight: bold; background-color: #ff4757; color: white; border: none; border-radius: 8px; cursor: pointer; box-shadow: 0 4px 6px rgba(255, 71, 87, 0.3); transition: all 0.2s; }
            button:hover { background-color: #ff6b81; transform: translateY(-2px); }
            button:active { background-color: #ff4757; transform: translateY(0); }
        </style>
    </head>
    <body>
        <h2>大会大屏控制中心</h2>
        <p>点击下方按钮将大屏和数据恢复到初始状态</p>
        <button onclick="resetSystem()">一键复位重置</button>

        <script>
            function resetSystem() {
                // 1. 弹出密码输入框
                let pwd = prompt("🛑 警告：重置操作不可逆！\\n请输入管理员密码：");

                // 如果用户点击了取消，或者什么都没输入
                if (pwd === null || pwd.trim() === "") {
                    return; 
                }

                // 2. 再次确认
                if(confirm("确定要清空所有预约数据并重置大屏吗？")) {
                    // 3. 将密码发送给后端验证
                    fetch('/api_reset', { 
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json'
                        },
                        body: JSON.stringify({ password: pwd })
                    })
                    .then(res => res.json())
                    .then(data => {
                        if(data.status === 'success') {
                            alert("✅ " + data.msg);
                        } else {
                            alert("❌ " + data.msg);
                        }
                    })
                    .catch(err => alert("重置请求失败，请检查网络！"));
                }
            }
        </script>
    </body>
    </html>
    '''


# ================= 新增：处理重置请求的API =================
@app.route('/api_reset', methods=['POST'])
def api_reset():
    global total_sales, sales_history
    try:
        # 1. 获取前端传来的 JSON 数据和密码
        data = request.get_json() or {}
        input_password = data.get('password', '')

        # 2. 校验密码
        if input_password != ADMIN_PASSWORD:
            return jsonify({'status': 'error', 'msg': '密码错误，拒绝重置！'})

        # 3. 密码正确，执行后端数据清零
        total_sales = 0
        sales_history.clear()

        # 4. 向所有连接的大屏发送重置指令
        socketio.emit('reset_screen')

        return jsonify({'status': 'success', 'msg': '验证通过！后端数据已清零，大屏已复位！'})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)})

if __name__ == '__main__':
    print(f"\n=============================================")
    print(f"大屏后台服务已成功启动！")
    print(f"请在浏览器中使用【服务器公网IP】替换下方的中文字符进行访问：")
    print(f"1. 经销商扫码页: http://你的服务器公网IP:5000/input")
    print(f"2. 现场大屏展示: http://你的服务器公网IP:5000/screen")
    print(f"3. 后台重置面板: http://你的服务器公网IP:5000/admin_control")
    print(f"=============================================\n")

    # host='0.0.0.0' 确保了它可以被外网访问
    socketio.run(app, host='0.0.0.0', port=5000)