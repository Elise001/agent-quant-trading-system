import { defineStore } from 'pinia';
import { getBatchAnalysis, runBatchAnalysis } from '../api/analysis';
import type {
  AnalysisBatchDetail,
  AnalysisBatchRunRequest,
  AnalysisBatchRunResponse,
  AnalysisResultBundle,
  TaskRunDetail
} from '../types/contracts';

interface AnalysisState {
  activeRunId: string;
  activeBundle: AnalysisResultBundle | null;
  activeTaskRun: TaskRunDetail | null;
  activeBatch: AnalysisBatchRunResponse | AnalysisBatchDetail | null;
  activeBatchId: string;
  batchLoading: boolean;
  batchError: string;
}

function getErrorMessage(error: unknown): string {
  if (typeof error === 'object' && error !== null && 'response' in error) {
    const response = (error as { response?: { data?: { detail?: string } } }).response;
    if (response?.data?.detail) {
      return response.data.detail;
    }
  }
  if (error instanceof Error) {
    return error.message;
  }
  return '批量分析接口请求失败';
}

export const useAnalysisStore = defineStore('analysis', {
  state: (): AnalysisState => ({
    activeRunId: '',
    activeBundle: null,
    activeTaskRun: null,
    activeBatch: null,
    activeBatchId: '',
    batchLoading: false,
    batchError: ''
  }),
  actions: {
    setActiveRunId(runId: string) {
      this.activeRunId = runId;
    },
    setActiveBundle(bundle: AnalysisResultBundle) {
      this.activeBundle = bundle;
      this.activeRunId = bundle.decision.run_id;
    },
    setActiveTaskRun(taskRun: TaskRunDetail) {
      this.activeTaskRun = taskRun;
    },
    async submitBatchAnalysis(payload: AnalysisBatchRunRequest) {
      this.batchLoading = true;
      this.batchError = '';
      try {
        const batch = await runBatchAnalysis(payload);
        this.activeBatch = batch;
        this.activeBatchId = batch.batch_id;
        return batch;
      } catch (error) {
        this.batchError = getErrorMessage(error);
        throw error;
      } finally {
        this.batchLoading = false;
      }
    },
    async refreshBatchAnalysis(batchId?: string) {
      const targetBatchId = batchId || this.activeBatchId;
      if (!targetBatchId) {
        return null;
      }

      this.batchLoading = true;
      this.batchError = '';
      try {
        const batch = await getBatchAnalysis(targetBatchId);
        this.activeBatch = batch;
        this.activeBatchId = batch.batch_id;
        return batch;
      } catch (error) {
        this.batchError = getErrorMessage(error);
        throw error;
      } finally {
        this.batchLoading = false;
      }
    }
  }
});
