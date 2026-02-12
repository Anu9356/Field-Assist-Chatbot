import React from 'react';
import { Plus, MessageSquare } from 'lucide-react';
import { use_chat } from '../../context/chat_context';
import clsx from 'clsx';

interface SidebarProps {
  is_mobile_open: boolean;
  on_close: () => void;
}

export const ChatSidebar: React.FC<SidebarProps> = ({ is_mobile_open, on_close }) => {
  const { sessions, current_session_id, create_new_session, switch_session } = use_chat();

  const handle_new_chat = () => {
    create_new_session();
    if (window.innerWidth < 768) on_close(); // Close sidebar on mobile after clicking
  };

  const handle_switch = (id: string) => {
    switch_session(id);
    if (window.innerWidth < 768) on_close();
  };

  return (
    <>
      {/* Mobile Overlay */}
      {is_mobile_open && (
        <div 
          className="fixed inset-0 bg-black/50 z-20 md:hidden"
          onClick={on_close}
        />
      )}

      {/* Sidebar Container */}
      <aside className={clsx(
        "fixed md:static inset-y-0 left-0 z-30 w-64 bg-gray-900 text-gray-100 transform transition-transform duration-300 ease-in-out flex flex-col",
        is_mobile_open ? "translate-x-0" : "-translate-x-full md:translate-x-0"
      )}>
        
        {/* Header: New Chat Button */}
        <div className="p-4 border-b border-gray-700">
          <button 
            onClick={handle_new_chat}
            className="w-full flex items-center gap-3 px-4 py-3 bg-gray-800 hover:bg-gray-700 rounded-lg transition-colors text-sm font-medium border border-gray-700"
          >
            <Plus className="w-4 h-4" />
            New Chat
          </button>
        </div>

        {/* Session List */}
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          <p className="px-4 py-2 text-xs font-semibold text-gray-500 uppercase tracking-wider">
            Recent
          </p>
          
          {sessions.map((session) => (
            <button
              key={session.id}
              onClick={() => handle_switch(session.id)}
              className={clsx(
                "w-full flex items-center gap-3 px-4 py-3 text-sm rounded-lg transition-colors text-left truncate",
                current_session_id === session.id 
                  ? "bg-gray-800 text-white" // Active State
                  : "text-gray-400 hover:bg-gray-800/50 hover:text-gray-200"
              )}
            >
              <MessageSquare className="w-4 h-4 flex-shrink-0" />
              <span className="truncate">{session.title}</span>
            </button>
          ))}
        </div>

        {/* Footer: User Profile / Settings */}
        <div className="p-4 border-t border-gray-800">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-gradient-to-tr from-blue-500 to-purple-500 flex items-center justify-center text-xs font-bold">
              FT
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-medium truncate">Field Technician</p>
              <p className="text-xs text-gray-500 truncate">Online</p>
            </div>
          </div>
        </div>
      </aside>
    </>
  );
};