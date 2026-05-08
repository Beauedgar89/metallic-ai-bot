from . import app_module


def dispatch_standard(*args):
    if len(args) == 6:
        _, _, params, df_series, df_roll, column_maps = args
        return app_module.dispatch_standard(params, df_series, df_roll, column_maps)
    if len(args) == 4:
        params, df_series, df_roll, column_maps = args
        return app_module.dispatch_standard(params, df_series, df_roll, column_maps)
    raise TypeError("dispatch_standard expects either 4 args or legacy 6 args")


def dispatch_shift_lookup(*args):
    if len(args) == 5:
        _, _, params, user_input, memory = args
        return app_module.dispatch_shift_lookup(params, user_input, memory)
    if len(args) == 3:
        params, user_input, memory = args
        return app_module.dispatch_shift_lookup(params, user_input, memory)
    raise TypeError("dispatch_shift_lookup expects either 3 args or legacy 5 args")


def dispatch_maintenance_lookup(*args):
    if len(args) == 5:
        _, _, params, user_input, memory = args
        return app_module.dispatch_maintenance_lookup(params, user_input, memory)
    if len(args) == 3:
        params, user_input, memory = args
        return app_module.dispatch_maintenance_lookup(params, user_input, memory)
    raise TypeError("dispatch_maintenance_lookup expects either 3 args or legacy 5 args")


def dispatch_fault_lookup(*args):
    if len(args) == 5:
        _, _, params, user_input, memory = args
        return app_module.dispatch_fault_lookup(params, user_input, memory)
    if len(args) == 3:
        params, user_input, memory = args
        return app_module.dispatch_fault_lookup(params, user_input, memory)
    raise TypeError("dispatch_fault_lookup expects either 3 args or legacy 5 args")


def dispatch_cq20_detail(*args):
    if len(args) == 5:
        _, _, params, user_input, memory = args
        return app_module.dispatch_cq20_detail(params, user_input, memory)
    if len(args) == 3:
        params, user_input, memory = args
        return app_module.dispatch_cq20_detail(params, user_input, memory)
    raise TypeError("dispatch_cq20_detail expects either 3 args or legacy 5 args")


def dispatch_rubber_lookup(*args):
    if len(args) == 5:
        _, _, params, user_input, memory = args
        return app_module.dispatch_rubber_lookup(params, user_input, memory)
    if len(args) == 3:
        params, user_input, memory = args
        return app_module.dispatch_rubber_lookup(params, user_input, memory)
    raise TypeError("dispatch_rubber_lookup expects either 3 args or legacy 5 args")


def dispatch_shift_summary(*args):
    if len(args) == 5:
        _, _, params, user_input, memory = args
        return app_module.dispatch_shift_summary(params, user_input, memory)
    if len(args) == 3:
        params, user_input, memory = args
        return app_module.dispatch_shift_summary(params, user_input, memory)
    raise TypeError("dispatch_shift_summary expects either 3 args or legacy 5 args")


def dispatch_downtime_lookup(*args):
    if len(args) == 5:
        _, _, params, user_input, memory = args
        return app_module.dispatch_downtime_lookup(params, user_input, memory)
    if len(args) == 3:
        params, user_input, memory = args
        return app_module.dispatch_downtime_lookup(params, user_input, memory)
    raise TypeError("dispatch_downtime_lookup expects either 3 args or legacy 5 args")


def dispatch_scrap_lookup(*args):
    if len(args) == 5:
        _, _, params, user_input, memory = args
        return app_module.dispatch_scrap_lookup(params, user_input, memory)
    if len(args) == 3:
        params, user_input, memory = args
        return app_module.dispatch_scrap_lookup(params, user_input, memory)
    raise TypeError("dispatch_scrap_lookup expects either 3 args or legacy 5 args")


def dispatch_doc_lookup(*args):
    if len(args) == 4:
        _, _, user_input, memory = args
        return app_module.dispatch_doc_lookup(user_input, memory)
    if len(args) == 2:
        user_input, memory = args
        return app_module.dispatch_doc_lookup(user_input, memory)
    raise TypeError("dispatch_doc_lookup expects either 2 args or legacy 4 args")


def dispatch_doc_download(*args):
    if len(args) == 4:
        _, _, user_input, memory = args
        return app_module.dispatch_doc_download(user_input, memory)
    if len(args) == 2:
        user_input, memory = args
        return app_module.dispatch_doc_download(user_input, memory)
    raise TypeError("dispatch_doc_download expects either 2 args or legacy 4 args")


def dispatch_memory_write(*args):
    if len(args) == 4:
        _, _, user_input, memory = args
        return app_module.dispatch_memory_write(user_input, memory)
    if len(args) == 2:
        user_input, memory = args
        return app_module.dispatch_memory_write(user_input, memory)
    raise TypeError("dispatch_memory_write expects either 2 args or legacy 4 args")


def dispatch_export_request(*args):
    if len(args) == 5:
        _, _, user_input, memory, chart_code = args
        return app_module.dispatch_export_request(user_input, memory, chart_code)
    if len(args) == 3:
        user_input, memory, chart_code = args
        return app_module.dispatch_export_request(user_input, memory, chart_code)
    raise TypeError("dispatch_export_request expects either 3 args or legacy 5 args")
