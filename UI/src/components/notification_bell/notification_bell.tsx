import React, { useState, useEffect, useRef } from 'react';
import clsx from 'clsx';
import { Bell, CheckCircle } from 'lucide-react';
import { api } from '../../services/api';
import type { AppNotification } from '../../types';

interface NotificationBellProps {
  className?: string;
  onNotificationClick?: (discrepancyId: string) => void;
}

/**
 * *
 *  * Notification Bell functionality.
 *  * @param {any} { className, onNotificationClick } - The { className, onNotificationClick } parameter.
 *  * @returns {any} The computed result.
 */
export const NotificationBell: React.FC<NotificationBellProps> = ({ className, onNotificationClick }) => {
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isOpen, setIsOpen] = useState(false);
  const [sortMode, setSortMode] = useState<'date' | 'priority'>('date');
  const dropdownRef = useRef<HTMLDivElement>(null);

  const sortedNotifications = [...notifications].sort((a, b) => {
    // Always put unread first
    if (!a.is_read && b.is_read) return -1;
    if (a.is_read && !b.is_read) return 1;

    if (sortMode === 'date') {
      return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    } else {
      const priorityWeight: Record<string, number> = { 'Critical': 4, 'High': 3, 'Normal': 2, 'Low': 1 };
      const weightA = a.discrepancy_priority ? priorityWeight[a.discrepancy_priority] || 0 : 0;
      const weightB = b.discrepancy_priority ? priorityWeight[b.discrepancy_priority] || 0 : 0;
      if (weightA !== weightB) return weightB - weightA;
      return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
    }
  });

  const fetchNotifications = async () => {
    try {
      const res = await api.getNotifications(20, 0);
      setNotifications(res.results);
      setUnreadCount(res.results.filter(n => !n.is_read).length);
    } catch (e) {
      console.error("Failed to fetch notifications", e);
    }
  };

  useEffect(() => {
    fetchNotifications();
    // Poll every 30 seconds for new notifications
    const interval = setInterval(fetchNotifications, 30000);
    return () => clearInterval(interval);
  }, []);

  // Close dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [isOpen]);

  const handleMarkAsRead = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await api.markNotificationRead(id);
      setNotifications(prev => prev.map(n => n.id === id ? { ...n, is_read: true } : n));
      setUnreadCount(prev => Math.max(0, prev - 1));
    } catch (err) {
      console.error("Failed to mark notification as read", err);
    }
  };

  const handleNotificationClick = async (notif: AppNotification) => {
    if (!notif.is_read) {
      try {
        await api.markNotificationRead(notif.id);
        setNotifications(prev => prev.map(n => n.id === notif.id ? { ...n, is_read: true } : n));
        setUnreadCount(prev => Math.max(0, prev - 1));
      } catch (err) { }
    }
    setIsOpen(false);
    if (notif.discrepancy_id && onNotificationClick) {
      onNotificationClick(notif.discrepancy_id);
    }
  };

  return (
    <div className={clsx("relative", className)} ref={dropdownRef}>
      <button 
        onClick={() => setIsOpen(!isOpen)}
        className="relative p-2 text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200 transition-colors rounded-full hover:bg-gray-100 dark:hover:bg-gray-700"
        title="Notifications"
      >
        <Bell className="w-5 h-5" />
        {unreadCount > 0 && (
          <span className="absolute top-0.5 right-0.5 w-4 h-4 bg-red-500 text-white text-[10px] font-bold flex items-center justify-center rounded-full border border-white dark:border-gray-800">
            {unreadCount > 9 ? '9+' : unreadCount}
          </span>
        )}
      </button>

      {isOpen && (
        <div className="absolute top-full right-0 mt-2 w-[400px] bg-white dark:bg-gray-800 shadow-xl border border-gray-200 dark:border-gray-700 rounded-xl z-50 animate-in fade-in zoom-in-95 duration-200 overflow-hidden">
          <div className="p-3 border-b border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-800/80 flex items-center justify-between">
            <h3 className="font-semibold text-gray-800 dark:text-white flex items-center gap-2">
              Notifications
              {unreadCount > 0 && (
                <span className="text-xs bg-blue-100 text-blue-800 dark:bg-blue-900/40 dark:text-blue-300 py-0.5 px-2 rounded-full font-medium">
                  {unreadCount} unread
                </span>
              )}
            </h3>
            
            <select
              value={sortMode}
              onChange={(e) => setSortMode(e.target.value as 'date' | 'priority')}
              className="text-xs bg-white dark:bg-gray-700 border border-gray-200 dark:border-gray-600 rounded-md px-2 py-1 text-gray-700 dark:text-gray-200 outline-none"
            >
              <option value="date">Sort: Recent</option>
              <option value="priority">Sort: Priority</option>
            </select>
          </div>
          
          <div className="max-h-[400px] overflow-y-auto">
            {sortedNotifications.length === 0 ? (
              <div className="p-6 text-center text-gray-500 dark:text-gray-400 text-sm">
                No notifications yet.
              </div>
            ) : (
              <ul className="divide-y divide-gray-100 dark:divide-gray-700">
                {sortedNotifications.map(notif => (
                  <li 
                    key={notif.id}
                    onClick={() => handleNotificationClick(notif)}
                    className={clsx(
                      "p-3 hover:bg-gray-50 dark:hover:bg-gray-700/50 cursor-pointer transition-colors relative group border-l-4",
                      !notif.is_read ? "border-blue-500 bg-blue-50/50 dark:bg-blue-900/20" : "border-transparent"
                    )}
                  >
                    <div className={clsx("pl-2 pr-6 text-sm text-gray-800 dark:text-gray-100", !notif.is_read && "font-semibold")}>
                      {notif.message}
                    </div>

                    {/* Metadata Badges */}
                    {(notif.work_order_id || notif.technician_name || notif.discrepancy_priority) && (
                      <div className="pl-2 mt-2 flex flex-wrap gap-1.5">
                        {notif.discrepancy_priority && (
                          <span className={clsx(
                            "px-1.5 py-0.5 text-[10px] font-bold rounded-sm uppercase tracking-wide",
                            notif.discrepancy_priority.toLowerCase() === 'critical' ? 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400' :
                            notif.discrepancy_priority.toLowerCase() === 'high' ? 'bg-orange-100 text-orange-800 dark:bg-orange-900/30 dark:text-orange-400' :
                            'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300'
                          )}>
                            {notif.discrepancy_priority}
                          </span>
                        )}
                        {notif.work_order_id && (
                          <span className="px-1.5 py-0.5 text-[10px] font-medium bg-indigo-50 text-indigo-700 dark:bg-indigo-900/30 dark:text-indigo-300 rounded-sm">
                            WO: {notif.work_order_id}
                          </span>
                        )}
                        {notif.equipment_id && (
                          <span className="px-1.5 py-0.5 text-[10px] font-medium bg-emerald-50 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300 rounded-sm">
                            EQ: {notif.equipment_id}
                          </span>
                        )}
                        {notif.technician_name && (
                          <span className="px-1.5 py-0.5 text-[10px] font-medium bg-purple-50 text-purple-700 dark:bg-purple-900/30 dark:text-purple-300 rounded-sm">
                            @{notif.technician_name}
                          </span>
                        )}
                      </div>
                    )}
                    
                    {notif.discrepancy_description && (
                      <div className="pl-2 mt-1.5 text-xs text-gray-500 dark:text-gray-400 line-clamp-2">
                        "{notif.discrepancy_description}"
                      </div>
                    )}

                    <div className="pl-2 mt-2 text-[10px] text-gray-400 flex justify-between items-center">
                      <span>{new Date(notif.created_at).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</span>
                      
                      {!notif.is_read && (
                        <button 
                          onClick={(e) => handleMarkAsRead(notif.id, e)}
                          className="opacity-0 group-hover:opacity-100 text-blue-600 dark:text-blue-400 hover:text-blue-800 dark:hover:text-blue-300 transition-opacity flex items-center gap-1"
                          title="Mark as read"
                        >
                          <CheckCircle className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
          
        </div>
      )}
    </div>
  );
};
