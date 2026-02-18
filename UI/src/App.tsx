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
const ProtectedRoute = ({ children, requireAdmin = false }: { children: JSX.Element, requireAdmin?: boolean }) => {
  const { isAuthenticated, isAdmin } = useAuth();

  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (requireAdmin && !isAdmin) return <Navigate to="/chat" replace />;

  return children;
};

// Placeholder Pages
const Login = () => {
  const { login } = useAuth();
  const navigate = useNavigate();

  const handle_login = (role: 'technician' | 'admin') => {
    // A. Update the User State
    login(role);

    // B. Force Navigation (This was missing!)
    if (role === 'admin') {
      navigate('/admin');
    } else {
      navigate('/chat');
    }
  };

  return (
    <div className="flex flex-col items-center justify-center h-screen space-y-6 bg-gray-50 dark:bg-gray-900">
      <h1 className="text-3xl font-bold text-gray-800 dark:text-white">Field Assistant</h1>
      
      <div className="flex gap-4">
        {/* Login as Technician */}
        <button 
          onClick={() => handle_login('technician')} 
          className="px-6 py-3 bg-blue-600 hover:bg-blue-700 text-white rounded-lg shadow-md transition-all"
        >
          Login as Technician
        </button>

        {/* Login as Admin */}
        <button 
          onClick={() => handle_login('admin')} 
          className="px-6 py-3 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg shadow-md transition-all"
        >
          Login as Admin
        </button>
      </div>
    </div>
  );
};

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