import React from 'react';
import { Plus, MessageSquare } from 'lucide-react';
import { use_chat } from '../../../context/chat_context';
import clsx from 'clsx';
import styles from './chat_sidebar.module.css';

interface SidebarProps {
  is_mobile_open: boolean;
  on_close: () => void;
}

export const ChatSidebar: React.FC<SidebarProps> = ({ is_mobile_open, on_close }) => {
  const { sessions, current_session_id, create_new_session, switch_session } = use_chat();

  const handle_new_chat = () => {
    create_new_session();
    if (window.innerWidth < 768) on_close(); 
  };

  const handle_switch = (id: string) => {
    switch_session(id);
    if (window.innerWidth < 768) on_close();
  };

  return (
    <>
      {/* Mobile Overlay */}
      {is_mobile_open && (
        <div className={styles.mobileOverlay} onClick={on_close} />
      )}

      {/* Sidebar Container */}
      <aside className={clsx(styles.sidebar, is_mobile_open && styles.sidebarOpen)}>
        
        {/* Header */}
        <div className={styles.header}>
          <button onClick={handle_new_chat} className={styles.newChatBtn}>
            <Plus className="w-4 h-4" />
            New Chat
          </button>
        </div>

        {/* Session List */}
        <div className={styles.listContainer}>
          <p className={styles.sectionTitle}>Recent</p>
          
          {sessions.map((session) => (
            <button
              key={session.id}
              onClick={() => handle_switch(session.id)}
              className={clsx(
                styles.sessionBtn,
                current_session_id === session.id && styles.sessionBtnActive
              )}
            >
              <MessageSquare className="w-4 h-4 flex-shrink-0" />
              <span className="truncate">{session.title}</span>
            </button>
          ))}
        </div>

        {/* Footer */}
        <div className={styles.footer}>
          <div className={styles.avatar}>FT</div>
          <div className={styles.userInfo}>
            <p className={styles.userName}>Field Technician</p>
            <p className={styles.userStatus}>Online</p>
          </div>
        </div>
      </aside>
    </>
  );
};