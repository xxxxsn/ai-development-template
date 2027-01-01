# Spring Boot 服务约定

适用于采用 Spring Boot 的 Java 服务。与 [Java 规范](../java/README.md)、[接口约定](../../rules/API.md) 配合。优先遵循原工程的包结构、构建工具和依赖管理。

## 开发顺序

1. 识别应用入口、控制器、服务、仓储和现有异常处理方式。确认同一用例是否还会由定时任务、消息监听或管理后台调用。
2. 请求对象定义格式约束，应用服务负责资源归属、幂等、事务和状态变化。领域逻辑由独立类型封装，数据库记录对象不直接作为对外响应。
3. 明确事务从哪里进入、在哪里结束。使用框架代理时，不能仅因内部方法加了注解就假定已经过事务边界。用实际回滚用例验证。
4. 配置按环境注入。必要配置缺失时给可定位提示，错误信息只输出变量名称。可选外部能力未启用时不主动连接。
5. 测试分为纯计算、请求映射、数据库事务和全应用启动。选择能覆盖失败原因的最小层次。

## 示例：预约写入边界

以下为类内设计片段。`repository`、`outbox`、`permission` 和 `idempotency` 为项目自定义协作者。需要可靠通知时使用同库事件表，投递在提交之后执行。

```java
@Transactional
public BookingResult create(Actor actor, BookingCommand cmd) {
    permission.requireRoomAccess(actor, cmd.roomId());
    // 同一请求重试必须得到原结果，不能重复占用会议室。
    return idempotency.once(actor, cmd.requestId(), cmd, () -> {
        repository.lockRoom(actor.organizationId(), cmd.roomId());
        repository.ensureAvailable(cmd.roomId(), cmd.start(), cmd.end());
        BookingResult result = repository.insert(actor, cmd);
        outbox.appendBookingCreated(result.id());
        return result;
    });
}
```

**正例**：事务经应用服务入口调用，幂等键和业务写入在相同数据库事务内。插入事件失败时抛出受当前回滚策略覆盖的异常，并通过独立查询确认预约未持久化。

**反例**：在事务内部捕获所有异常、仅记录日志并正常返回，导致上层收到成功响应而数据库处于部分更新状态。

## 配置与运行

| 检查项 | 实施要点 |
|---|---|
| 配置来源 | 区分应用配置、启动参数、JVM 选项、容器环境变量。样例配置不得假设所有启动方式都自动读取本地文件 |
| 健康检查 | 将进程存活和关键依赖就绪分开。可选服务降级时说明功能边界 |
| 异步任务 | 明确身份、追踪号和事务边界；不要假定请求线程状态自动传递 |
| 连接和超时 | 控制外部请求等待时间及连接池占用；避免持有数据库锁等待远程结果 |

## 完成检查

- [ ] 最小环境能够启动，缺必要配置可定位且不泄露实值。
- [ ] 统一错误响应在输入错误、权限拒绝、资源冲突时一致。
- [ ] 已用真实事务入口验证回滚、重复请求和并发冲突。
- [ ] 定时任务和消息入口与 HTTP 入口复用关键业务规则。
