import { createContext, useContext, useState, type ReactNode } from 'react';

// 1. Define the User Type
interface User {
  id: string;
  name: string;
  role: 'technician' | 'admin';
}

// 2. Define the Context Shape
interface AuthContextType {
  user: User | null;
  login: (role: 'technician' | 'admin') => void;
  logout: () => void;
  isAuthenticated: boolean;
  isAdmin: boolean;
}

// 3. Create Context (Start with undefined)
const AuthContext = createContext<AuthContextType | undefined>(undefined);

// 4. Create the Provider
export const AuthProvider = ({ children }: { children: ReactNode }) => {
  const [user, setUser] = useState<User | null>(null);

  const login = (role: 'technician' | 'admin') => {
    // Simulating a login - normally you'd fetch from an API here
    setUser({
      id: '123',
      name: role === 'admin' ? 'System Admin' : 'Field Tech',
      role: role,
    });
  };

  const logout = () => {
    setUser(null);
  };

  const value = {
    user,
    login,
    logout,
    isAuthenticated: !!user,
    isAdmin: user?.role === 'admin',
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

// 5. Create the Hook
export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};