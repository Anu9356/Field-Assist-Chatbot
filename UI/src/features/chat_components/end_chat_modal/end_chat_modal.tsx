import { useEffect, useMemo, useState } from 'react';
import clsx from 'clsx';
import { X } from 'lucide-react';
import { api } from '../../../services/api';
import styles from './end_chat_modal.module.css';

type WorkOrderOption = { work_order_id: string; title: string; work_type: string };
type EquipmentOption = { equipment_id: string; equipment_name: string; model: string };

interface EndChatModalProps {
  isOpen: boolean;
  onClose: () => void;
  userId?: number | null;
  sessionId?: string | null;
  onSaved?: () => void;
}

const statusOptions = [
  { value: 'open', label: 'Open' },
  { value: 'inprogress', label: 'In Progress' },
  { value: 'closed', label: 'Closed' },
  { value: 'escalated', label: 'Escalated' },
];

/**
 * *
 *  * End Chat Modal functionality.
 *  * @param {EndChatModalProps} { isOpen, onClose, userId, sessionId, onSaved } - The { isOpen, onClose, userId, sessionId, onSaved } parameter.
 *  * @returns {any} The computed result.
 */
export const EndChatModal = ({ isOpen, onClose, userId, sessionId, onSaved }: EndChatModalProps) => {
  const [status, setStatus] = useState('open');
  const [workOrders, setWorkOrders] = useState<WorkOrderOption[]>([]);
  const [workOrderId, setWorkOrderId] = useState('');
  const [equipment, setEquipment] = useState<EquipmentOption | null>(null);
  const [modelNumber, setModelNumber] = useState('');
  const [workType, setWorkType] = useState('');
  const [jobDate, setJobDate] = useState('');
  const [issues, setIssues] = useState('');
  const [resolutionSummary, setResolutionSummary] = useState('');
  const [userNotes, setUserNotes] = useState('');
  const [outcome, setOutcome] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const requiresDetails = status === 'closed' || status === 'escalated';

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    setError(null);
    const uid = Number(userId);
    if (!Number.isFinite(uid)) {
      setError('User id not available.');
      setLoading(false);
      return;
    }
    api.getFieldAssistWorkOrders(uid)
      .then((res) => setWorkOrders(res.work_orders || []))
      .catch((e: any) => setError(e?.message || 'Failed to load work orders'))
      .finally(() => setLoading(false));
  }, [isOpen, userId]);

  useEffect(() => {
    if (!workOrderId) {
      setEquipment(null);
      return;
    }
    api.getFieldAssistEquipment(workOrderId)
      .then((res) => setEquipment(res))
      .catch(() => setEquipment(null));
  }, [workOrderId]);

  useEffect(() => {
    if (!isOpen) return;
    const selected = workOrders.find((w) => w.work_order_id === workOrderId);
    if (selected) {
      setWorkType(selected.work_type || '');
    }
  }, [workOrderId, workOrders, isOpen]);

  const canSubmit = useMemo(() => {
    if (!requiresDetails) return true;
    return Boolean(
      status &&
      workOrderId &&
      equipment?.equipment_id &&
      modelNumber &&
      workType &&
      jobDate &&
      issues &&
      resolutionSummary &&
      userNotes &&
      outcome
    );
  }, [
    requiresDetails,
    status,
    workOrderId,
    equipment,
    modelNumber,
    workType,
    jobDate,
    issues,
    resolutionSummary,
    userNotes,
    outcome,
  ]);

  const handleSave = async () => {
    setError(null);
    if (!sessionId) {
      setError('Session id not available.');
      return;
    }
    if (!workOrderId || !equipment?.equipment_id) {
      setError('Work order and equipment are required.');
      return;
    }
    if (!canSubmit) {
      setError('Please complete all required fields.');
      return;
    }

    const payload = {
      work_order_id: workOrderId,
      equipment_id: equipment?.equipment_id,
      model_number: modelNumber || undefined,
      work_type: workType || undefined,
      job_date: jobDate || undefined,
      issues_encountered: issues || undefined,
      resolution_summary: resolutionSummary || undefined,
      user_notes: userNotes || undefined,
      outcome: outcome || undefined,
      work_order_status: status,
    };

    try {
      setLoading(true);
      await api.ingestHistoricalJob(sessionId, payload);
      if (onSaved) onSaved();
      onClose();
    } catch (e: any) {
      setError(e?.message || 'Failed to save job');
    } finally {
      setLoading(false);
    }
  };

  if (!isOpen) return null;

  return (
    <div className={styles.overlay}>
      <div className={clsx(styles.modal, 'bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 shadow-xl')}>
        <div className={clsx(styles.header, 'bg-gray-50 dark:bg-gray-800/50 border-gray-100 dark:border-gray-700')}>
          <h2 className={clsx(styles.title, 'text-gray-900 dark:text-white')}>End Chat</h2>
          <button onClick={onClose} className={clsx(styles.closeBtn, 'text-gray-400 hover:text-gray-600 hover:bg-gray-200 dark:hover:text-gray-200 dark:hover:bg-gray-700')}>
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className={styles.content}>
          {error && <div className={styles.error}>{error}</div>}

          <div className={styles.field}>
            <label>Status</label>
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              {statusOptions.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </div>

          <div className={styles.field}>
            <label>Work Order ID</label>
            <select value={workOrderId} onChange={(e) => setWorkOrderId(e.target.value)} disabled={loading}>
              <option value="">Select work order</option>
              {workOrders.map((w) => (
                <option key={w.work_order_id} value={w.work_order_id}>
                  {w.work_order_id} — {w.title}
                </option>
              ))}
            </select>
          </div>

          <div className={styles.field}>
            <label>Equipment</label>
            <select value={equipment?.equipment_id || ''} onChange={() => {}} disabled>
              <option value="">{equipment ? `${equipment.equipment_name} (${equipment.model || 'Model N/A'})` : 'Select work order first'}</option>
            </select>
          </div>

          {requiresDetails ? (
            <>
              <div className={styles.field}>
                <label>Model Number</label>
                <input value={modelNumber} onChange={(e) => setModelNumber(e.target.value)} />
              </div>
              <div className={styles.field}>
                <label>Work Type</label>
                <input value={workType} onChange={(e) => setWorkType(e.target.value)} />
              </div>
              <div className={styles.field}>
                <label>Job Date</label>
                <input type="datetime-local" value={jobDate} onChange={(e) => setJobDate(e.target.value)} />
              </div>
              <div className={styles.field}>
                <label>Issues Encountered</label>
                <textarea value={issues} onChange={(e) => setIssues(e.target.value)} />
              </div>
              <div className={styles.field}>
                <label>Resolution Summary</label>
                <textarea value={resolutionSummary} onChange={(e) => setResolutionSummary(e.target.value)} />
              </div>
              <div className={styles.field}>
                <label>User Notes</label>
                <textarea value={userNotes} onChange={(e) => setUserNotes(e.target.value)} />
              </div>
              <div className={styles.field}>
                <label>Outcome</label>
                <input value={outcome} onChange={(e) => setOutcome(e.target.value)} />
              </div>
            </>
          ) : (
            <div className={styles.info}>
              For Open or In Progress, you can close the modal and continue later.
            </div>
          )}
        </div>

        <div className={clsx(styles.footer, 'bg-gray-50 dark:bg-gray-800/50 border-gray-100 dark:border-gray-700')}>
          <button onClick={onClose} className={styles.secondaryBtn}>Cancel</button>
          <button onClick={handleSave} className={styles.primaryBtn} disabled={!canSubmit || loading}>
            Save
          </button>
        </div>
      </div>
    </div>
  );
};
