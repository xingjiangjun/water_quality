import axios from 'axios'
import { ElMessage } from 'element-plus'

const http = axios.create({
  baseURL: `${import.meta.env.VITE_API_BASE_URL ?? ''}/api/v1`,
  timeout: 15000
})

http.interceptors.response.use(
  (response) => response,
  (error) => {
    // 统一的友好错误提示，不静默吞掉错误
    let message = '请求失败，请检查后端服务是否启动'
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') {
      message = detail
    } else if (Array.isArray(detail) && detail.length > 0) {
      message = `参数校验失败：${detail[0].loc?.slice(1).join('.')} ${detail[0].msg}`
    } else if (error.code === 'ECONNABORTED') {
      message = '请求超时，请稍后重试'
    }
    ElMessage.error(message)
    return Promise.reject(error)
  }
)

export default http
