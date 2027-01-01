# React 组件与状态实践

适用于 React 客户端。若框架已经提供路由加载、缓存、表单或服务端渲染能力，优先沿用当前方案。不要仅为符合示例重复引入请求层。

## 判断状态与副作用

1. 能由当前属性和状态直接推导的结果在渲染时计算。对高成本计算先测量再使用缓存。
2. 用户提交、删除、付款等由明确交互发起。挂载、重渲染或开发环境重复检查不应产生不可重复的业务行为。
3. 外部订阅与计时器由副作用管理，依赖变化和组件卸载时清理。异步加载处理旧响应和失败状态。
4. 列表使用业务身份作为键。排序、筛选或插入后，键必须继续指向同一对象。
5. 区分首次加载、后台更新、空结果、错误与过期。若使用服务端渲染，初次渲染避免依赖本地时间、随机值或仅浏览器可用的对象。

## 示例：按业务标识维护多选

```tsx
import { useState } from 'react'

type Room = { id: string; name: string }

export function RoomList({ rooms }: { rooms: Room[] }) {
  const [selected, setSelected] = useState<Set<string>>(() => new Set())

  function toggle(id: string) {
    setSelected(previous => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  return (
    <ul>
      {rooms.map(room => (
        <li key={room.id}>
          <label>
            <input type="checkbox" checked={selected.has(room.id)}
                   onChange={() => toggle(room.id)} />
            {room.name}
          </label>
        </li>
      ))}
    </ul>
  )
}
```

**正例**：选中 A 室后切换排序，复选框仍对应 A 室。示例保留暂时不在列表中的已选项；如果产品要求只选择当前可见项，提交前应按明确规则取交集。

**反例**：使用数组下标作为可变列表的身份，排序后选择发生错位。原地修改同一个集合并返回它，也会让状态变化难以被正确识别。

## 完成检查

- [ ] 排序、过滤、分页后选择行为符合产品定义。
- [ ] 提交由用户事件发起，重复触发时服务端有相应保护。
- [ ] 请求、订阅和计时器均有清理路径，切换身份不会复用旧缓存。
- [ ] 测试从用户可见行为验证，不依赖内部变量或组件私有结构。
- [ ] 需要服务端渲染时，确认首屏输出与接管阶段一致。
