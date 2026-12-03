"""Simple Web UI without FastAPI dependency."""

# Simple HTML UI that can be served by any web server
SIMPLE_UI_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CodeHarness - AI Coding Assistant</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            padding: 20px;
        }

        .container {
            background: white;
            border-radius: 16px;
            box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
            max-width: 1200px;
            width: 100%;
            padding: 40px;
        }

        h1 {
            color: #667eea;
            font-size: 2.5rem;
            margin-bottom: 10px;
        }

        .subtitle {
            color: #666;
            font-size: 1.1rem;
            margin-bottom: 30px;
        }

        .chat-container {
            border: 1px solid #e0e0e0;
            border-radius: 12px;
            height: 500px;
            display: flex;
            flex-direction: column;
        }

        .messages {
            flex: 1;
            overflow-y: auto;
            padding: 20px;
            background: #f8f9fa;
        }

        .message {
            margin-bottom: 15px;
            padding: 12px 16px;
            border-radius: 8px;
            max-width: 80%;
        }

        .message.user {
            background: #667eea;
            color: white;
            margin-left: auto;
        }

        .message.assistant {
            background: white;
            border: 1px solid #e0e0e0;
        }

        .input-area {
            display: flex;
            gap: 10px;
            padding: 20px;
            border-top: 1px solid #e0e0e0;
        }

        input {
            flex: 1;
            padding: 12px 16px;
            border: 1px solid #e0e0e0;
            border-radius: 8px;
            font-size: 1rem;
        }

        button {
            padding: 12px 24px;
            background: #667eea;
            color: white;
            border: none;
            border-radius: 8px;
            font-size: 1rem;
            cursor: pointer;
            transition: background 0.2s;
        }

        button:hover {
            background: #5568d3;
        }

        button:disabled {
            background: #ccc;
            cursor: not-allowed;
        }

        .features {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 20px;
            margin-top: 30px;
        }

        .feature {
            padding: 20px;
            background: #f8f9fa;
            border-radius: 8px;
            border: 1px solid #e0e0e0;
        }

        .feature h3 {
            color: #667eea;
            margin-bottom: 10px;
        }

        .status {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 10px;
            background: #f8f9fa;
            border-radius: 8px;
            margin-bottom: 20px;
        }

        .status-dot {
            width: 12px;
            height: 12px;
            border-radius: 50%;
            background: #4caf50;
            animation: pulse 2s infinite;
        }

        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.5; }
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>🤖 CodeHarness</h1>
        <p class="subtitle">AI-Powered Coding Assistant</p>

        <div class="status">
            <div class="status-dot"></div>
            <span>System Ready</span>
        </div>

        <div class="chat-container">
            <div class="messages" id="messages">
                <div class="message assistant">
                    <strong>Assistant:</strong> Hello! I'm CodeHarness, your AI coding assistant. How can I help you today?
                </div>
            </div>
            <div class="input-area">
                <input
                    type="text"
                    id="messageInput"
                    placeholder="Type your message..."
                    onkeypress="if(event.key === 'Enter') sendMessage()"
                />
                <button onclick="sendMessage()" id="sendButton">Send</button>
            </div>
        </div>

        <div class="features">
            <div class="feature">
                <h3>✨ Multi-turn Conversations</h3>
                <p>Maintains context across multiple interactions</p>
            </div>
            <div class="feature">
                <h3>🔧 Built-in Tools</h3>
                <p>File operations, shell commands, and more</p>
            </div>
            <div class="feature">
                <h3>🧩 Extensible</h3>
                <p>Skills, MCP, and Hook system</p>
            </div>
            <div class="feature">
                <h3>🤝 Multi-Agent</h3>
                <p>Collaborate with specialized agents</p>
            </div>
        </div>
    </div>

    <script>
        const API_BASE = window.location.origin + '/api';
        let workspaceId = null;
        let sessionId = null;

        async function sendMessage() {
            const input = document.getElementById('messageInput');
            const message = input.value.trim();

            if (!message) return;

            addMessage('user', message);
            input.value = '';

            const sendButton = document.getElementById('sendButton');
            sendButton.disabled = true;

            try {
                // For demo, just echo the message
                await new Promise(resolve => setTimeout(resolve, 500));
                addMessage('assistant', 'I received your message: "' + message + '". Full API integration coming soon!');
            } catch (error) {
                addMessage('assistant', 'Error: ' + error.message);
            } finally {
                sendButton.disabled = false;
            }
        }

        function addMessage(role, content) {
            const messagesDiv = document.getElementById('messages');
            const messageDiv = document.createElement('div');
            messageDiv.className = `message ${role}`;
            messageDiv.innerHTML = `<strong>${role === 'user' ? 'You' : 'Assistant'}:</strong> ${content}`;
            messagesDiv.appendChild(messageDiv);
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
        }
    </script>
</body>
</html>
"""


def save_ui_html(output_path: str = "index.html") -> None:
    """
    Save UI HTML to file.

    Args:
        output_path: Output file path
    """
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(SIMPLE_UI_HTML)


def get_ui_html() -> str:
    """
    Get UI HTML content.

    Returns:
        HTML string
    """
    return SIMPLE_UI_HTML


# Component specifications for future React implementation
REACT_COMPONENTS = {
    "App": "Main application component",
    "ChatContainer": "Chat interface with messages and input",
    "MessageList": "Scrollable list of messages",
    "MessageInput": "Input box with send button",
    "Workspace": "Workspace selector and management",
    "SessionList": "List of recent sessions",
    "FeatureGrid": "Grid of feature cards",
    "StatusBar": "Connection status indicator",
}


REACT_STRUCTURE = """
web/
├── public/
│   └── index.html
├── src/
│   ├── components/
│   │   ├── ChatContainer.jsx
│   │   ├── MessageList.jsx
│   │   ├── MessageInput.jsx
│   │   ├── Workspace.jsx
│   │   ├── SessionList.jsx
│   │   └── FeatureGrid.jsx
│   ├── hooks/
│   │   ├── useWebSocket.js
│   │   └── useApi.js
│   ├── services/
│   │   └── api.js
│   ├── App.jsx
│   └── index.js
├── package.json
└── README.md
"""
