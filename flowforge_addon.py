# ============================================================
# FlowForge — AI-Powered 3D Asset Optimizer for Blender
# Version: 1.1.0  |  Blender 3.x / 4.x / 5.x compatible
# Install: Edit → Preferences → Add-ons → Install → enable
# ============================================================

bl_info = {
    "name":        "FlowForge",
    "author":      "FlowForge",
    "version":     (1, 1, 0),
    "blender":     (3, 0, 0),
    "location":    "View3D › Sidebar › FlowForge",
    "description": "AI-powered 3D asset optimizer — analyzes your mesh and suggests one-click fixes.",
    "category":    "Mesh",
}

import bpy


# ──────────────────────────────────────────────────────────
# GLOBAL STATE  (module-level dict — survives all Blender
# versions; scene attributes are unreliable in Blender 5+)
# ──────────────────────────────────────────────────────────

_FF_STATE = {
    "status":       "ready",
    "message":      "Select an object and click Analyze.",
    "suggestions":  [],
    "before_polys": None,
    "after_polys":  None,
    "object_name":  "",
    "object_type":  "",
}


def _reset_state():
    _FF_STATE.update({
        "status":       "ready",
        "message":      "Select an object and click Analyze.",
        "suggestions":  [],
        "before_polys": None,
        "after_polys":  None,
        "object_name":  "",
        "object_type":  "",
    })


# ──────────────────────────────────────────────────────────
# SUGGESTION ENGINE
# ──────────────────────────────────────────────────────────

def generate_suggestions(meta):
    suggestions = []
    poly_count  = meta.get("poly_count", 0)
    obj_type    = meta.get("type", "")

    if obj_type != "MESH":
        suggestions.append({"label": "Convert to Mesh", "action": "CONVERT_MESH"})
        return suggestions

    if poly_count > 500_000:
        suggestions.append({"label": "Decimate  - Aggressive (10%)", "action": "DECIMATE_AGGRESSIVE"})
        suggestions.append({"label": "Decimate  - Light (50%)",       "action": "DECIMATE_LIGHT"})
        suggestions.append({"label": "Apply Smooth Shading",           "action": "SMOOTH"})
    elif poly_count > 50_000:
        suggestions.append({"label": "Decimate Mesh (50%)",            "action": "DECIMATE_LIGHT"})
        suggestions.append({"label": "Apply Smooth Shading",           "action": "SMOOTH"})
    elif poly_count < 1_000:
        suggestions.append({"label": "Add Subdivision Surface",        "action": "SUBDIVIDE"})
        suggestions.append({"label": "Add Multires Modifier",          "action": "MULTIRES"})
    else:
        suggestions.append({"label": "Apply Smooth Shading",           "action": "SMOOTH"})
        suggestions.append({"label": "Apply Flat Shading",             "action": "FLAT"})

    suggestions.append({"label": "Smart UV Unwrap",                    "action": "UV_UNWRAP"})
    suggestions.append({"label": "Recalculate Normals (Outward)",      "action": "NORMALS"})
    suggestions.append({"label": "Merge Doubles by Distance",          "action": "MERGE_DOUBLES"})

    return suggestions


# ──────────────────────────────────────────────────────────
# ACTION SYSTEM
# ──────────────────────────────────────────────────────────

def apply_action(action, context):
    obj = context.active_object
    if obj is None:
        return False, "No active object."

    try:
        if action == "DECIMATE_AGGRESSIVE":
            mod = obj.modifiers.new(name="FF_Decimate", type='DECIMATE')
            mod.ratio = 0.10
            return True, "Decimate modifier added (ratio 0.10)."

        elif action == "DECIMATE_LIGHT":
            mod = obj.modifiers.new(name="FF_Decimate", type='DECIMATE')
            mod.ratio = 0.50
            return True, "Decimate modifier added (ratio 0.50)."

        elif action == "SMOOTH":
            bpy.ops.object.shade_smooth()
            return True, "Smooth shading applied."

        elif action == "FLAT":
            bpy.ops.object.shade_flat()
            return True, "Flat shading applied."

        elif action == "UV_UNWRAP":
            if obj.type != 'MESH':
                return False, "UV Unwrap requires a mesh."
            prev = obj.mode
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.smart_project(angle_limit=66.0, island_margin=0.02)
            bpy.ops.object.mode_set(mode=prev)
            return True, "Smart UV Unwrap completed."

        elif action == "SUBDIVIDE":
            mod = obj.modifiers.new(name="FF_Subsurf", type='SUBSURF')
            mod.levels = 2
            mod.render_levels = 2
            return True, "Subdivision Surface added (level 2)."

        elif action == "MULTIRES":
            obj.modifiers.new(name="FF_Multires", type='MULTIRES')
            return True, "Multires modifier added."

        elif action == "NORMALS":
            prev = obj.mode
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.mesh.normals_make_consistent(inside=False)
            bpy.ops.object.mode_set(mode=prev)
            return True, "Normals recalculated outward."

        elif action == "MERGE_DOUBLES":
            prev = obj.mode
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.mesh.remove_doubles(threshold=0.0001)
            bpy.ops.object.mode_set(mode=prev)
            return True, "Merged vertices by distance."

        elif action == "CONVERT_MESH":
            bpy.ops.object.convert(target='MESH')
            return True, "Object converted to mesh."

        else:
            return False, f"Unknown action: {action}"

    except Exception as e:
        return False, f"Error: {e}"


# ──────────────────────────────────────────────────────────
# OPERATORS
# ──────────────────────────────────────────────────────────

class FLOWFORGE_OT_analyze(bpy.types.Operator):
    """Analyze the selected object and generate optimization suggestions."""
    bl_idname  = "flowforge.analyze"
    bl_label   = "Analyze Scene"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.active_object

        if obj is None:
            _FF_STATE["status"]      = "error"
            _FF_STATE["message"]     = "No object selected — click an object first."
            _FF_STATE["suggestions"] = []
            return {'FINISHED'}

        poly_count = 0
        if obj.type == 'MESH' and obj.data:
            poly_count = len(obj.data.polygons)

        meta = {"name": obj.name, "type": obj.type, "poly_count": poly_count}
        suggestions = generate_suggestions(meta)

        _FF_STATE.update({
            "status":       "done",
            "object_name":  meta["name"],
            "object_type":  meta["type"],
            "before_polys": poly_count,
            "after_polys":  None,
            "suggestions":  suggestions,
            "message":      f"{meta['name']}  |  {meta['type']}  |  {poly_count:,} polys",
        })

        self.report({'INFO'}, f"FlowForge: {len(suggestions)} suggestions ready.")
        return {'FINISHED'}


class FLOWFORGE_OT_apply_action(bpy.types.Operator):
    """Apply a FlowForge optimization."""
    bl_idname  = "flowforge.apply_action"
    bl_label   = "Apply FlowForge Action"
    bl_options = {'REGISTER', 'UNDO'}

    action: bpy.props.StringProperty(name="Action", default="")  # type: ignore

    def execute(self, context):
        success, msg = apply_action(self.action, context)

        if success:
            self.report({'INFO'}, f"FlowForge: {msg}")
            _FF_STATE["message"] = f"Done: {msg}"

            obj = context.active_object
            if obj and obj.type == 'MESH':
                depsgraph = context.evaluated_depsgraph_get()
                obj_eval  = obj.evaluated_get(depsgraph)
                _FF_STATE["after_polys"] = len(obj_eval.data.polygons)
        else:
            self.report({'WARNING'}, f"FlowForge: {msg}")
            _FF_STATE["message"] = f"Warning: {msg}"

        return {'FINISHED'}


class FLOWFORGE_OT_reset(bpy.types.Operator):
    """Reset the FlowForge panel."""
    bl_idname = "flowforge.reset"
    bl_label  = "Reset FlowForge"

    def execute(self, context):
        _reset_state()
        return {'FINISHED'}


# ──────────────────────────────────────────────────────────
# UI PANEL
# ──────────────────────────────────────────────────────────

class FLOWFORGE_PT_main(bpy.types.Panel):
    """FlowForge N-panel."""
    bl_label       = "FlowForge"
    bl_idname      = "FLOWFORGE_PT_main"
    bl_space_type  = "VIEW_3D"
    bl_region_type = "UI"
    bl_category    = "FlowForge"

    def draw(self, context):
        layout = self.layout
        state  = _FF_STATE
        obj    = context.active_object

        # Header
        box = layout.box()
        box.label(text="FlowForge Optimizer", icon='MODIFIER')

        # Live object info
        info = layout.box()
        if obj:
            info.label(text=f"Object:  {obj.name}", icon='OBJECT_DATA')
            info.label(text=f"Type:    {obj.type}")
            if obj.type == 'MESH' and obj.data:
                info.label(text=f"Polys:   {len(obj.data.polygons):,}")
        else:
            info.label(text="No object selected.", icon='ERROR')

        layout.separator()

        # Analyze button
        row = layout.row()
        row.scale_y = 1.5
        row.operator("flowforge.analyze", text="Analyze Scene", icon='VIEWZOOM')

        layout.separator()

        # Status
        stat = layout.box()
        icon = 'ERROR' if state["status"] == "error" else 'INFO'
        stat.label(text=state["message"], icon=icon)

        # Before / After poly count
        before = state["before_polys"]
        after  = state["after_polys"]
        if before is not None:
            ba = layout.box()
            ba.label(text="Poly Count", icon='MESH_DATA')
            row = ba.row()
            row.label(text=f"Before: {before:,}")
            if after is not None:
                diff = after - before
                sign = "+" if diff >= 0 else ""
                row.label(text=f"After: {after:,}  ({sign}{diff:,})")

        # Suggestions
        suggestions = state["suggestions"]
        if suggestions:
            layout.separator()
            sug = layout.box()
            sug.label(text="Suggestions:", icon='LIGHT')
            for s in suggestions:
                op = sug.operator(
                    "flowforge.apply_action",
                    text=s["label"],
                    icon='PLAY',
                )
                op.action = s["action"]

        # Reset
        layout.separator()
        layout.operator("flowforge.reset", text="Reset", icon='X')


# ──────────────────────────────────────────────────────────
# REGISTRATION
# ──────────────────────────────────────────────────────────

_CLASSES = [
    FLOWFORGE_OT_analyze,
    FLOWFORGE_OT_apply_action,
    FLOWFORGE_OT_reset,
    FLOWFORGE_PT_main,
]


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    print("[FlowForge v1.1] Registered — press N in the 3D Viewport, open the FlowForge tab.")


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
    print("[FlowForge] Unregistered.")


if __name__ == "__main__":
    register()
