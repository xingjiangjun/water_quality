<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import axios from 'axios'
import http from '@/api/http'

const props = defineProps<{ task: 'dosage_forward' | 'multimodal'; label: string }>()
const visible = ref(false)
const range = ref<string[] | null>(null)
const name = ref('')
const busy = ref(false)
function open() {
  range.value = null
  name.value = ''
  visible.value = true
}
defineExpose({ open })
async function submit(save: boolean) {
  const params = {start: range.value?.[0], end: range.value?.[1], name: save ? name.value.trim() : undefined}
  const path = '/datasets/training-table/' + props.task
  busy.value = true
  try {
    if (save) {
      try {
        await http.post(path, null, {params})
      } catch (err) {
        if (!axios.isAxiosError(err) || err.response?.status !== 409) return
        await ElMessageBox.confirm('替换模型中心的同名训练集？', '确认替换')
        await http.post(path, null, {params: {...params, replace: true}})
      }
      ElMessage.success('已保存到模型中心')
    } else {
      const {data} = await http.get(path, {params, responseType: 'blob'})
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = props.task + '.csv'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 30000)
    }
    visible.value = false
  } catch { /* 取消或请求失败，保留当前选择 */ }
  finally { busy.value = false }
}
</script>
<template>
  <el-button type="success" @click="open">{{ label }}</el-button>
  <el-dialog v-model="visible" title="导出训练集" width="min(500px, 95vw)" append-to-body>
    <el-form label-position="top">
      <el-form-item label="原水采样日期（留空表示全部已处理历史）">
        <el-date-picker v-model="range" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" />
      </el-form-item>
      <el-form-item label="数据集名称（仅保存到模型中心时填写）">
        <el-input v-model="name" maxlength="48" placeholder="如：11月全量" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="busy" @click="submit(false)">下载到本地</el-button>
      <el-button type="primary" :disabled="busy || !name.trim()" @click="submit(true)">保存到模型中心</el-button>
    </template>
  </el-dialog>
</template>
