const API_BASE = '/api';

const loginForm = document.getElementById('loginForm');
const loginButton = document.getElementById('loginButton');
const loginMessage = document.getElementById('loginMessage');

function showMessage(text, type = 'error') {
    loginMessage.textContent = text;
    loginMessage.className = 'message ' + type;
    loginMessage.hidden = false;
}

function hideMessage() {
    loginMessage.hidden = true;
}

function setLoading(loading) {
    loginButton.disabled = loading;
    loginButton.textContent = loading ? 'Signing in...' : 'Sign In';
}

async function handleLogin(event) {
    event.preventDefault();
    hideMessage();

    const email = document.getElementById('email').value.trim();
    const password = document.getElementById('password').value;

    if (!email || !password) {
        showMessage('Please enter both email and password.');
        return;
    }

    setLoading(true);

    try {
        const response = await fetch(API_BASE + '/employees/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password })
        });

        const data = await response.json();

        if (!response.ok) {
            showMessage(data.detail || 'Login failed. Please check your credentials.');
            return;
        }

        // Store token and employee info securely
        const token = data.access_token;
        const employee = data.employee || {};

        localStorage.setItem('agentflow_token', token);
        localStorage.setItem('agentflow_employee', JSON.stringify(employee));

        // Redirect to dashboard
        window.location.href = '/static/admin/index.html';
    } catch (error) {
        showMessage('Unable to connect to the server. Please try again later.');
    } finally {
        setLoading(false);
    }
}

loginForm.addEventListener('submit', handleLogin);

// Clear any stale message on load
hideMessage();
