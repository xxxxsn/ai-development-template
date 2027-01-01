# Vue 3 页面实践

用于现有 Vue 3 应用或明确采用 Vue 3 的新项目。复用已有路由、状态管理、组件库和测试工具。项目只需一页时不必为所有变量引入全局状态管理。

## 组件及状态归属

| 位置 | 建议保存 | 注意点 |
|---|---|---|
| 页面路由 | 可书签的公开筛选、分页、当前视图 | 解析并校验地址参数，私有草稿不放地址栏 |
| 页面组件 | 临时输入、弹窗、选中项 | 同一组件被不同路由复用时处理参数变化 |
| 组合式函数 | 请求生命周期、可复用交互规则 | 清理订阅、定时器和未完成请求 |
| 跨页状态 | 当前身份摘要、偏好、跨页使用的选择 | 主体变更时清空旧数据，避免泄露上一次登录内容 |
| 服务端 | 预约状态、余额、权限与最终提交结果 | 界面展示不能替代服务端校验 |

## 示例：切换房间时防止旧请求回写

```ts
import { ref, watch, type Ref } from 'vue'

type Slot = { start: string; end: string }
type Loader = (room: string, signal: AbortSignal) => Promise<Slot[]>

export function useSlots(room: Ref<string>, load: Loader) {
  const rows = ref<Slot[]>([])
  const busy = ref(false)
  const error = ref('')

  watch(room, async (value, _previous, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    const { signal } = controller
    rows.value = []
    error.value = ''
    busy.value = Boolean(value)
    if (!value) return
    try {
      const next = await load(value, signal)
      if (!signal.aborted) rows.value = next
    } catch {
      if (!signal.aborted) error.value = '时段加载失败，请重试'
    } finally {
      if (!signal.aborted) busy.value = false
    }
  }, { immediate: true })

  return { rows, busy, error }
}
```

**正例**：在组件初始化时同步注册侦听器，参数变化或作用域销毁时取消旧请求；成功、失败和清理路径都检查取消状态。上例演示切换房间，因此清空旧房间数据；同一房间后台刷新可保留旧值并标时间。

**反例**：只在挂载时读取一次路由参数，导航到另一个房间却仍显示前一房间数据；或每次更新都新建图表实例而从不释放。

## 完成检查

- [ ] 类型检查、构建与关键交互测试已执行或记录缺失条件。
- [ ] 首次进入、参数切换、浏览器返回、刷新及退出均有预期。
- [ ] 父子组件通过明确的属性和事件传递数据，避免隐式修改外部对象。
- [ ] 快速切换不出现旧数据、旧错误或错误的加载状态。
- [ ] 对照[前端约定](../../rules/FRONTEND.md)核验主题、尺寸、键盘和空态。
