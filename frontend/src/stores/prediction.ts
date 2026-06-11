import { defineStore } from 'pinia'
import type { TurbidityPredictionResponse } from '@/types/prediction'

/** 本次会话内的预测历史，便于在页面间回看 */
export const usePredictionStore = defineStore('prediction', {
  state: () => ({
    history: [] as TurbidityPredictionResponse[]
  }),
  actions: {
    addRecord(record: TurbidityPredictionResponse) {
      this.history.unshift(record)
      if (this.history.length > 20) this.history.pop()
    }
  }
})
