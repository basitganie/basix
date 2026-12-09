# languages.py - extra syntax-highlighting languages for Basix, defined in Python (no rebuild needed).
#
# Seeded into ~/.basix/plugins on first run.  Edit freely, or add your own in .basixrc / any plugin:
#
#   basix.syntax('zig', ['.zig'],
#                keywords=['fn', 'pub', 'const', 'var', 'if', 'else', 'while', 'for', 'return', 'switch', 'try'],
#                types=['u8', 'i32', 'usize', 'bool', 'void'],      # drawn in the second keyword colour
#                line_comment='//', block_comment=None, quotes='"\'', ignore_case=False)
#
# The keywords also feed the autocomplete popup.  Calling basix.syntax() again with the same name
# replaces the old definition, and open buffers are re-coloured immediately (:reload to try changes).
import basix

if not hasattr(basix, 'syntax'):
    raise RuntimeError('languages.py needs a newer Basix build (missing basix.syntax)')


def _lang(name, exts, kw, types='', lc='//', bc=('/*', '*/'), quotes='"\'', ic=False):
    basix.syntax(name, exts.split(), keywords=kw.split(), types=types.split(), line_comment=lc,
                 block_comment=bc, quotes=quotes, ignore_case=ic)


_lang('java', '.java',
      'abstract assert break case catch class continue default do else enum extends final finally for goto if implements '
      'import instanceof interface native new package private protected public return static strictfp super switch '
      'synchronized this throw throws transient try volatile while var record sealed permits yield true false null',
      'int long short byte char float double boolean void String Object Integer List Map Set')
_lang('kotlin', '.kt .kts',
      'abstract annotation as break by catch class companion const constructor continue crossinline data delegate do else '
      'enum external final finally for fun get if import in infix init inline inner interface internal is it lateinit '
      'lazy noinline object open operator out override package private protected public reified return sealed set super '
      'suspend this throw try typealias val var vararg when where while true false null',
      'Int Long Short Byte Char Float Double Boolean Unit String Any Nothing List Map Set Array')
_lang('csharp', '.cs',
      'abstract as base break case catch checked class const continue default delegate do else enum event explicit extern '
      'finally fixed for foreach goto if implicit in interface internal is lock namespace new operator out override params '
      'private protected public readonly ref return sealed sizeof stackalloc static struct switch this throw try typeof '
      'unchecked unsafe using virtual volatile while async await var record init get set yield true false null',
      'int long short byte char float double decimal bool void string object uint ulong ushort sbyte')
_lang('dart', '.dart',
      'abstract as assert async await break case catch class const continue covariant default deferred do else enum '
      'export extends extension external factory final finally for get hide if implements import in interface is late '
      'library mixin new on operator part required rethrow return sealed set show static super switch sync this throw '
      'try typedef var while with yield true false null',
      'int double num bool String void dynamic Object List Map Set Future Stream Widget BuildContext State Key')
_lang('swift', '.swift',
      'associatedtype break case catch class continue default defer deinit do else enum extension fallthrough fileprivate '
      'for func guard if import in init inout internal is let nil open operator override private protocol public repeat '
      'rethrows return self Self static struct subscript super switch throw throws try typealias var where while async '
      'await actor some any true false',
      'Int Double Float Bool String Character Array Dictionary Set Optional Any Void')
_lang('php', '.php .phtml',
      'abstract and array as break callable case catch class clone const continue declare default do echo else elseif '
      'empty enddeclare endfor endforeach endif endswitch endwhile extends final finally fn for foreach function global '
      'goto if implements include include_once instanceof insteadof interface isset list match namespace new or print '
      'private protected public readonly require require_once return static switch throw trait try unset use var while '
      'xor yield true false null', 'int float string bool array object void mixed', lc='//', bc=('/*', '*/'))
_lang('ruby', '.rb .rake .gemspec',
      'alias and begin break case class def defined? do else elsif end ensure false for if in module next nil not or '
      'redo rescue retry return self super then true undef unless until when while yield require require_relative '
      'attr_accessor attr_reader attr_writer puts', '', lc='#', bc=('=begin', '=end'))
_lang('lua', '.lua',
      'and break do else elseif end false for function goto if in local nil not or repeat return then true until while',
      'string table math io os', lc='--', bc=('--[[', ']]'))
_lang('sql', '.sql',
      'select from where and or not in is null like between join inner left right outer full cross on as group by '
      'order having limit offset union all distinct insert into values update set delete create table alter drop index '
      'view primary key foreign references default unique check constraint exists case when then else end asc desc '
      'begin commit rollback transaction with returning', 'int integer bigint smallint text varchar char boolean date '
      'timestamp serial numeric decimal float real json uuid', lc='--', bc=('/*', '*/'), ic=True)
_lang('yaml', '.yaml .yml', 'true false null yes no on off', '', lc='#', bc=None)
_lang('toml', '.toml', 'true false', '', lc='#', bc=None)
_lang('ini', '.ini .cfg .conf', 'true false yes no on off', '', lc=';', bc=None)
_lang('makefile', '.mk Makefile',
      'ifeq ifneq ifdef ifndef else endif include define endef export override vpath', '', lc='#', bc=None)
