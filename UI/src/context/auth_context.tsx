import { createContext, useContext, useState, useEffect, type ReactNode } from 'react';

// 1. Define the User Type
interface User {
  id: string;
  name: string;
  email?: string;
  role: 'technician' | 'admin' | 'guest';
}

// 2. Define the Context Shape
interface AuthContextType {
  user: User | null;
  login: (token: string, userData: User) => void;
  logout: () => void;
  isAuthenticated: boolean;
  isAdmin: boolean;
  isGuest: boolean;
}

// 3. Create Context (Start with undefined)
const AuthContext = createContext<AuthContextType | undefined>(undefined);

// 4. Create the Provider
/**
 * *
 *  * Auth Provider functionality.
 *  * @param {{ children: ReactNode }} { children } - The { children } parameter.
 *  * @returns {any} The computed result.
 */
export const AuthProvider = ({ children }: { children: ReactNode }) => {
  const [user, setUser] = useState<User | null>(null);

  // Load from local storage on mount
  useEffect(() => {
    const token = localStorage.getItem('token');
    const storedUser = localStorage.getItem('user');
    if (token && storedUser) {
      try {
        setUser(JSON.parse(storedUser));
      } catch (e) {
        localStorage.removeItem('token');
        localStorage.removeItem('user');
      }
    }
  }, []);

  const login = (token: string, userData: User) => {
    localStorage.setItem('token', token);
    localStorage.setItem('user', JSON.stringify(userData));
    setUser(userData);
  };

  const logout = () => {
    localStorage.removeItem('token');
    localStorage.removeItem('user');
    setUser(null);
  };

  const value = {
    user,
    login,
    logout,
    isAuthenticated: !!user,
    isAdmin: user?.role === 'admin',
    isGuest: user?.role === 'guest',
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

// 5. Create the Hook
/**
 * *
 *  * Use Auth functionality.
 *  * @returns {any} The computed result.
 */
export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};