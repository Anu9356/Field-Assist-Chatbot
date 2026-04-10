import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { ThemeProvider } from './context/theme_context';
import { AuthProvider, useAuth } from './context/auth_context';
import { ChatProvider } from './context/chat_context';
import { TechnicianChat } from './pages/technician_chat/technician_chat';
import { VoiceProvider } from './context/voice_context';
import { AdminDashboard } from './pages/admin_dashboard/admin_dashboard';
import type { JSX } from 'react';
import { useNavigate } from 'react-router-dom';

// 1. Create a Protected Route Component
/**
 * Guarded route wrapper with optional admin-only access.
 * @param {Object} props - The component props.
 * @param {JSX.Element} props.children - The child components to render if authenticated.
 * @param {boolean} [props.requireAdmin=false] - Whether the route requires admin privileges.
 * @returns {JSX.Element} The rendered component or a navigation redirect.
 */
const ProtectedRoute = ({ children, requireAdmin = false }: { children: JSX.Element, requireAdmin?: boolean }) => {
  const { isAuthenticated, isAdmin } = useAuth();

  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (requireAdmin && !isAdmin) return <Navigate to="/chat" replace />;

  return children;
};

import { useState } from 'react';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

/**
 * Login/register UI with guest access support.
 * @returns {JSX.Element} The authentication UI.
 */
const Login = () => {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  /**
   * Submit login/register flow and persist auth on success.
   * @param {React.FormEvent} e - The form submission event.
   * @returns {Promise<void>} Resolves when the authentication is successful.
   */
  const handleAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const endpoint = mode === 'login' ? '/auth/login' : '/auth/register';
      const body = mode === 'login' ? { email, password } : { email, password, name, role: 'technician' };

      const res = await fetch(`${API_BASE_URL}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Authentication failed');

      login(data.access_token, { id: 'temp', name: data.name, email: data.email, role: data.role });

      if (data.role === 'admin') navigate('/admin');
      else navigate('/chat');
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  /**
   * Create a guest session and route to chat.
   * @returns {Promise<void>} Resolves when the guest session is created.
   */
  const handleGuest = async () => {
    setError('');
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/auth/guest`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Guest login failed');

      login(data.access_token, { id: 'guest', name: data.name, role: data.role });
      navigate('/chat');
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex flex-col items-center justify-center h-screen bg-gray-50 dark:bg-gray-900 p-4">
      <div className="bg-white dark:bg-gray-800 p-8 rounded-xl shadow-lg w-full max-w-md">
        <h1 className="text-3xl font-bold text-center text-gray-800 dark:text-white mb-6">Field Assistant</h1>

        {error && <div className="p-3 mb-4 text-sm text-red-500 bg-red-100 rounded-lg">{error}</div>}

        <form onSubmit={handleAuth} className="space-y-4">
          {mode === 'register' && (
            <div>
              <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">Name</label>
              <input type="text" value={name} onChange={e => setName(e.target.value)} required className="w-full mt-1 p-2 border rounded-md dark:bg-gray-700 dark:border-gray-600 dark:text-white" />
            </div>
          )}

          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">Email</label>
            <input type="email" value={email} onChange={e => setEmail(e.target.value)} required className="w-full mt-1 p-2 border rounded-md dark:bg-gray-700 dark:border-gray-600 dark:text-white" />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 dark:text-gray-300">Password</label>
            <input type="password" value={password} onChange={e => setPassword(e.target.value)} required className="w-full mt-1 p-2 border rounded-md dark:bg-gray-700 dark:border-gray-600 dark:text-white" />
          </div>

          <button type="submit" disabled={loading} className="w-full py-2 px-4 bg-blue-600 hover:bg-blue-700 text-white rounded-lg shadow-md transition-all font-medium">
            {loading ? 'Processing...' : (mode === 'login' ? 'Login' : 'Register')}
          </button>
        </form>

        <div className="mt-4 text-center">
          <button onClick={() => setMode(mode === 'login' ? 'register' : 'login')} className="text-sm text-blue-600 dark:text-blue-400 hover:underline">
            {mode === 'login' ? 'Need an account? Register' : 'Already have an account? Login'}
          </button>
        </div>

        <div className="mt-6 border-t dark:border-gray-700 pt-6">
          <button onClick={handleGuest} disabled={loading} className="w-full py-2 px-4 bg-gray-200 dark:bg-gray-700 hover:bg-gray-300 dark:hover:bg-gray-600 text-gray-800 dark:text-white rounded-lg transition-all font-medium">
            Continue as Guest
          </button>
        </div>
      </div>
    </div>
  );
};

/**
 * Root app router and providers.
 * @returns {JSX.Element} The root application component tree.
 */
function App() {
  return (
    <ThemeProvider>
      <AuthProvider> {/* <--- Wrap everything */}
        <BrowserRouter>
          <div className="min-h-screen w-full flex flex-col bg-ui-bg text-ui-text transition-colors">
            <Routes>
              <Route path="/login" element={<Login />} />

              {/* Protected Routes */}
              <Route path="/chat" element={
                <ProtectedRoute>
                  <VoiceProvider>
                    <ChatProvider>
                      <TechnicianChat />
                    </ChatProvider>
                  </VoiceProvider>
                </ProtectedRoute>
              } />

              <Route path="/admin" element={
                <ProtectedRoute requireAdmin={true}>
                  <AdminDashboard />
                </ProtectedRoute>
              } />

              <Route path="/" element={<Navigate to="/chat" replace />} />
            </Routes>
          </div>
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
